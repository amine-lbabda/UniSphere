"""
Gestion des utilisateurs — fonctionnalités avancées :
permissions, historique des connexions, suivi d'activité, comptes inactifs,
accompagnement, matching, guide de la plateforme.
"""

import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import intelligence
from .assistant import answer as assistant_answer
from .models import (
    LoginHistory,
    Notification,
    RolePermission,
    UserProfile,
)
from .permissions import (
    LOCKED_FOR_ADMIN,
    PERMISSIONS,
    permission_required,
    role_matrix,
)
from .roles import admin_required, student_required, teacher_required
from .llm import llm_configured


def _notify(user, title, message, level=Notification.Level.INFO, link=""):
    Notification.objects.create(
        recipient=user, title=title, message=message, level=level, link=link
    )


# ─── Console admin ─────────────────────────────────────────


@login_required
@admin_required
@permission_required("view_login_history")
def admin_login_history(request):
    qs = LoginHistory.objects.select_related("user", "user__profile")
    q = (request.GET.get("q") or "").strip()
    event = (request.GET.get("event") or "").strip()
    period = (request.GET.get("period") or "").strip()
    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(user__first_name__icontains=q)
            | Q(user__last_name__icontains=q)
            | Q(ip_address__icontains=q)
        )
    if event in dict(LoginHistory.Event.choices):
        qs = qs.filter(event=event)
    if period.isdigit():
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=int(period)))

    since = timezone.now() - timedelta(days=1)
    stats = {
        "logins_24h": LoginHistory.objects.filter(
            event=LoginHistory.Event.LOGIN, created_at__gte=since
        ).count(),
        "failed_24h": LoginHistory.objects.filter(
            event=LoginHistory.Event.FAILED, created_at__gte=since
        ).count(),
        "users_24h": LoginHistory.objects.filter(
            event=LoginHistory.Event.LOGIN, created_at__gte=since
        )
        .values("user")
        .distinct()
        .count(),
    }
    # Identifiants ciblés par plusieurs échecs récents (alerte sécurité).
    suspicious = (
        LoginHistory.objects.filter(
            event=LoginHistory.Event.FAILED,
            created_at__gte=timezone.now() - timedelta(days=7),
        )
        .values("username")
        .annotate(n=Count("id"))
        .filter(n__gte=3)
        .order_by("-n")[:5]
    )
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "courses/admin/login_history.html",
        {
            "page": page,
            "entries": page.object_list,
            "q": q,
            "event": event,
            "period": period,
            "events": LoginHistory.Event.choices,
            "stats": stats,
            "suspicious": suspicious,
        },
    )


@login_required
@admin_required
@permission_required("manage_permissions")
def admin_permissions(request):
    roles = UserProfile.Role.choices
    if request.method == "POST":
        if request.POST.get("reset"):
            RolePermission.objects.all().delete()
            from .admin_tools import audit
            from .models import AuditLog

            audit(request, AuditLog.Action.PERMISSIONS, "Permissions réinitialisées aux valeurs par défaut")
            messages.success(request, "Permissions réinitialisées aux valeurs par défaut.")
            return redirect("courses:admin_permissions")
        before = role_matrix()
        for code in PERMISSIONS:
            for role, _ in roles:
                if role == UserProfile.Role.ADMIN and code in LOCKED_FOR_ADMIN:
                    continue
                allowed = f"{role}__{code}" in request.POST
                RolePermission.objects.update_or_create(
                    role=role, codename=code, defaults={"allowed": allowed}
                )
        after = role_matrix()
        role_labels = dict(roles)
        changes = {
            f"{PERMISSIONS[c][0]} — {role_labels[r]}": ["Oui" if before[c][r] else "Non", "Oui" if after[c][r] else "Non"]
            for c in after for r in after[c] if before[c][r] != after[c][r]
        }
        if changes:
            from .admin_tools import audit
            from .models import AuditLog

            audit(request, AuditLog.Action.PERMISSIONS, f"Permissions modifiées ({len(changes)} changement(s))", changes=changes)
        messages.success(request, "Permissions enregistrées.")
        return redirect("courses:admin_permissions")

    matrix = role_matrix()
    groups = {}
    for code, (label, group, _) in PERMISSIONS.items():
        groups.setdefault(group, []).append(
            {
                "code": code,
                "label": label,
                "cells": [
                    {
                        "role": role,
                        "allowed": matrix[code][role],
                        "locked": role == UserProfile.Role.ADMIN and code in LOCKED_FOR_ADMIN,
                    }
                    for role, _ in roles
                ],
            }
        )
    role_counts = dict(
        UserProfile.objects.values_list("role").annotate(n=Count("id"))
    )
    return render(
        request,
        "courses/admin/permissions.html",
        {
            "groups": groups,
            "roles": [(r, l, role_counts.get(r, 0)) for r, l in roles],
        },
    )


@login_required
@admin_required
def admin_inactive_users(request):
    try:
        days = max(1, min(365, int(request.GET.get("days", 30))))
    except ValueError:
        days = 30
    role = (request.GET.get("role") or "").strip()

    if request.method == "POST":
        ids = [int(i) for i in request.POST.getlist("users") if i.isdigit()]
        action = request.POST.get("action")
        User = get_user_model()
        targets = User.objects.filter(pk__in=ids).exclude(pk=request.user.pk)
        if not targets:
            messages.warning(request, "Aucun compte sélectionné.")
        elif action == "deactivate":
            n = targets.update(is_active=False)
            messages.success(request, f"{n} compte(s) désactivé(s).")
        elif action == "remind":
            for u in targets:
                _notify(
                    u,
                    "Nous ne vous avons pas vu depuis un moment",
                    "Reconnectez-vous à UniSphere pour suivre vos modules et activités.",
                    level=Notification.Level.WARNING,
                )
            messages.success(request, f"Relance envoyée à {targets.count()} utilisateur(s).")
        return redirect(f"{request.path}?days={days}&role={role}")

    rows = intelligence.inactive_accounts(days=days, role=role)
    return render(
        request,
        "courses/admin/inactive_users.html",
        {
            "rows": rows,
            "days": days,
            "role": role,
            "roles": UserProfile.Role.choices,
            "never_count": sum(1 for r in rows if r["never"]),
            "deactivated_count": get_user_model().objects.filter(is_active=False).count(),
        },
    )


@login_required
@require_POST
def support_contact(request, pk):
    """Envoie une notification d'accompagnement à un étudiant (admin / enseignant)."""
    from .permissions import has_perm

    if not has_perm(request.user, "view_student_insights"):
        messages.error(request, "Permission refusée.")
        return redirect("courses:role_home")
    student = get_object_or_404(get_user_model(), pk=pk)
    msg = (request.POST.get("message") or "").strip() or (
        "Votre enseignant souhaite faire le point avec vous sur votre progression. "
        "N’hésitez pas à consulter vos recommandations personnalisées."
    )
    sender = request.user.get_full_name() or request.user.username
    _notify(
        student,
        f"Accompagnement — message de {sender}",
        msg,
        level=Notification.Level.INFO,
        link="/etudiant/recommandations/",
    )
    messages.success(
        request,
        f"Message d’accompagnement envoyé à {student.get_full_name() or student.username}.",
    )
    next_url = request.POST.get("next") or ""
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("courses:role_home")


def user_insights_context(user):
    """Données d'analyse affichées sur la fiche utilisateur (admin)."""
    profile = UserProfile.objects.filter(user=user).first()
    ctx = {
        "logins": user.login_history.all()[:8],
        "activities": user.activities.all()[:10],
        "login_count": user.login_history.filter(event=LoginHistory.Event.LOGIN).count(),
        "failed_count": user.login_history.filter(event=LoginHistory.Event.FAILED).count(),
        "last_seen": intelligence.last_seen(user),
    }
    if profile and profile.is_student:
        behavior = intelligence.learning_behavior(user)
        ctx.update(
            {
                "behavior": behavior,
                "support": intelligence.support_assessment(user, behavior),
            }
        )
    return ctx


# ─── Enseignant ────────────────────────────────────────────


@login_required
@teacher_required
@permission_required("view_student_insights")
def back_support(request):
    """Étudiants des modules de l'enseignant nécessitant un accompagnement."""
    User = get_user_model()
    students = User.objects.filter(
        enrollments__course__instructor=request.user,
        profile__role=UserProfile.Role.STUDENT,
        is_active=True,
    ).distinct()
    rows = intelligence.students_needing_support(students, min_score=0)
    from .models import StudentFollowUp

    follow = {f.student_id: f for f in StudentFollowUp.objects.filter(teacher=request.user)}
    for r in rows:
        r["followup"] = follow.get(r["user"].pk)
    return render(
        request,
        "courses/admin/support.html",
        {
            "rows": rows,
            "level": "",
            "shell": "layouts/teacher.html",
            "show_all": True,
            "teacher_space": True,
            "followup_choices": StudentFollowUp.Status.choices,
        },
    )


@login_required
@teacher_required
def staff_recommendations(request):
    """Recommandations par étudiant, classe par classe (enseignant : ses classes ; admin : toutes)."""
    from django.http import Http404

    from .roles import user_is_admin
    from .staff_recommendations import FILTERS, class_recommendations, visible_classes

    classes = visible_classes(request.user)
    codes = [code for code, _ in classes]
    level = (request.GET.get("classe") or "").strip()
    if level and level not in codes:
        raise Http404("Classe non accessible.")
    if not level and codes:
        level = codes[0]
    flt = (request.GET.get("filtre") or "").strip()
    rows, summary = class_recommendations(level, flt) if level else ([], None)
    is_admin = user_is_admin(request.user)
    return render(
        request,
        "courses/staff/recommendations.html",
        {
            "shell": "layouts/admin.html" if is_admin else "layouts/teacher.html",
            "page_url": "courses:admin_recommendations" if is_admin else "courses:back_recommendations",
            "classes": classes,
            "level": level,
            "filters": FILTERS,
            "flt": flt,
            "rows": rows,
            "summary": summary,
        },
    )


# ─── Étudiant ──────────────────────────────────────────────


@login_required
@student_required
@permission_required("use_matching")
def student_matching(request):
    """Camarades du même parcours : recherche, filtre par classe / type et tri."""
    from .classes import current_class, program_classes

    profile = request.user.profile
    all_matches = intelligence.match_students(request.user, limit=None, same_program=True)
    matches = list(all_matches)
    kind = (request.GET.get("kind") or "").strip()
    if kind:
        matches = [m for m in matches if m["kind"] == kind]
    group = (request.GET.get("classe") or "").strip()
    if group:
        matches = [m for m in matches if m["group"] == group]
    q = (request.GET.get("q") or "").strip()
    if q:
        needle = q.lower()

        def _hit(m):
            u, p = m["user"], m["profile"]
            hay = " ".join([u.get_full_name(), u.username, m["group"], *p.skill_list, *p.interest_list])
            return needle in hay.lower()

        matches = [m for m in matches if _hit(m)]
    sort = request.GET.get("tri") or "score"
    if sort == "nom":
        matches.sort(key=lambda m: (m["user"].last_name.lower(), m["user"].first_name.lower(), m["user"].username))
    elif sort == "classe":
        matches.sort(key=lambda m: (not m["group"], m["group"], -m["score"]))
    elif sort == "ma_classe":
        matches.sort(key=lambda m: (not m["same_class"], -m["score"]))
    else:
        sort = "score"
        matches.sort(key=lambda m: -m["score"])
    my_class = current_class(request.user)
    from .models import StudyPair

    open_pairs = {}
    for p in StudyPair.for_user(request.user).filter(
        status__in=[StudyPair.Status.PENDING, StudyPair.Status.ACCEPTED]
    ):
        open_pairs[p.partner_of(request.user).pk] = p
    from .models import UserPreferences

    closed = set(
        UserPreferences.objects.filter(
            user__in=[m["user"] for m in matches], accept_pair_invites=False
        ).values_list("user_id", flat=True)
    )
    for m in matches:
        m["pair"] = open_pairs.get(m["user"].pk)
        m["accepts"] = m["user"].pk not in closed
    return render(
        request,
        "courses/student/matching.html",
        {
            "matches": matches,
            "total": len(all_matches),
            "pairs_count": len(open_pairs),
            "kind": kind,
            "q": q,
            "sort": sort,
            "group": group,
            "my_class": my_class,
            "class_names": [g.name for g in program_classes(profile.academic_level)]
            or sorted({m["group"] for m in all_matches if m["group"]}),
            "sorts": [("score", "Compatibilité"), ("ma_classe", "Ma classe d’abord"), ("classe", "Classe"), ("nom", "Nom (A → Z)")],
            "program_label": profile.get_academic_level_display(),
            "filtered": bool(q or group or kind),
            "ai_enabled": llm_configured(),
            "kinds": ["Binôme d’entraide", "Profil similaire", "Camarade de parcours"],
            "has_tags": bool(profile.skill_list or profile.interest_list),
        },
    )


@login_required
@student_required
@require_POST
def student_match_contact(request, pk):
    """Ancienne route : crée désormais un espace binôme (voir pair_views)."""
    from .pair_views import pair_invite

    return pair_invite(request, pk)


# ─── Assistant ─────────────────────────────────────────────


@login_required
@require_POST
def assistant_ask(request):
    from .permissions import has_perm

    if not has_perm(request.user, "use_assistant"):
        return JsonResponse({"answer": "Le guide est désactivé pour votre rôle.", "links": []})
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        payload = {}
    question = (payload.get("q") or request.POST.get("q") or "")[:300]
    return JsonResponse(assistant_answer(request.user, question))


@login_required
@require_POST
def assistant_onboarding_done(request):
    UserProfile.objects.filter(user=request.user).update(onboarding_done=True)
    return JsonResponse({"ok": True})
