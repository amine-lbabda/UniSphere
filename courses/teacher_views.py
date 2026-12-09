"""
Espace enseignant — gestion des utilisateurs :
- « Mes étudiants » : recherche, filtres, fiche détaillée, export PDF ;
- suivi personnalisé (statut, notes privées, messages d'encouragement) ;
- feuille de présence par carte étudiant ;
- annonces groupées ;
- statistiques sur ses étudiants.

Un enseignant ne voit que les étudiants inscrits à SES modules
(l'administration voit tous les étudiants).
"""

import re
from collections import Counter
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import intelligence, teacher_ai
from .models import (
    Announcement,
    AttendanceRecord,
    AttendanceSession,
    Course,
    FollowUpNote,
    LoginHistory,
    Notification,
    StudentFollowUp,
    UserPreferences,
    UserProfile,
)
from .permissions import permission_required
from .programs import PROGRAM_CHOICES, PROGRAM_FILIERE, PROGRAM_LABELS, Filiere
from .roles import get_profile, teacher_required, user_is_admin

INACTIVE_DAYS = 30


# ─── Outils ───────────────────────────────────────────────


def my_students(teacher):
    """Étudiants visibles par l'enseignant : inscrits à ses modules ou dans ses groupes."""
    qs = get_user_model().objects.filter(profile__role=UserProfile.Role.STUDENT)
    if not user_is_admin(teacher):
        qs = qs.filter(Q(enrollments__course__instructor=teacher) | Q(student_groups__teachers=teacher))
    return qs.distinct().select_related("profile")


def _my_student_or_404(teacher, pk):
    student = my_students(teacher).filter(pk=pk).first()
    if student is None:
        raise Http404("Cet étudiant ne fait pas partie de vos modules.")
    return student


def _followups(teacher):
    return {f.student_id: f for f in StudentFollowUp.objects.filter(teacher=teacher)}


def _student_rows(teacher, students):
    """Une ligne enrichie par étudiant : modules, activité, accompagnement, suivi."""
    courses = Course.objects.filter(instructor=teacher) if not user_is_admin(teacher) else Course.objects.all()
    by_student = {}
    for sid, code in courses.filter(enrollments__student__in=students).values_list(
        "enrollments__student", "code"
    ):
        by_student.setdefault(sid, []).append(code)
    followups = _followups(teacher)
    absent = UserPreferences.absent_user_ids()
    from .models import StudentGroup

    group_of = {}
    for g in StudentGroup.objects.filter(academic_year=StudentGroup.current_year()).prefetch_related("students"):
        for s in g.students.all():
            group_of.setdefault(s.pk, []).append(g)
    now = timezone.now()
    rows = []
    for u in students:
        behavior = intelligence.learning_behavior(u)
        support = intelligence.support_assessment(u, behavior)
        seen = behavior["last_seen"]
        if not u.is_active:
            state = ("desactive", "Désactivé", "archived")
        elif seen and (now - seen).days < INACTIVE_DAYS:
            state = ("actif", "Actif", "published")
        else:
            state = ("inactif", "Inactif", "draft")
        rows.append({
            "user": u,
            "profile": u.profile,
            "courses": sorted(set(by_student.get(u.pk, []))),
            "behavior": behavior,
            "support": support,
            "last_seen": seen,
            "state": state,
            "absent": u.pk in absent,
            "followup": followups.get(u.pk),
            "groups": group_of.get(u.pk, []),
        })
    return rows


def _filter_rows(rows, params):
    q = (params.get("q") or "").strip().lower()
    filiere = params.get("filiere") or ""
    program = params.get("program") or ""
    state = params.get("state") or ""
    support = params.get("support") or ""
    follow = params.get("suivi") or ""
    group = params.get("groupe") or ""
    out = []
    for r in rows:
        u, p = r["user"], r["profile"]
        if q and q not in " ".join([u.username, u.first_name, u.last_name, u.email, p.student_id]).lower():
            continue
        if filiere and PROGRAM_FILIERE.get(p.academic_level) != filiere:
            continue
        if program and p.academic_level != program:
            continue
        if group and group not in [str(g.pk) for g in r["groups"]]:
            continue
        if state == "absent":
            if not r["absent"]:
                continue
        elif state and r["state"][0] != state:
            continue
        if support == "besoin" and not r["support"]["needs_support"]:
            continue
        if follow:
            current = r["followup"].status if r["followup"] else ""
            if follow == "none" and current:
                continue
            if follow != "none" and current != follow:
                continue
        out.append(r)
    return out


def _sort_rows(rows, key):
    if key == "risque":
        rows.sort(key=lambda r: -r["support"]["score"])
    elif key == "activite":
        epoch = timezone.now() - timedelta(days=36500)
        rows.sort(key=lambda r: r["last_seen"] or epoch, reverse=True)
    else:
        rows.sort(key=lambda r: (r["user"].last_name.lower(), r["user"].first_name.lower(), r["user"].username))
    return rows


def _filter_choices(rows):
    programs = Counter(r["profile"].academic_level for r in rows if r["profile"].academic_level)
    filieres = Counter(PROGRAM_FILIERE.get(code) for code in programs.elements())
    groups = Counter()
    names = {}
    for r in rows:
        for g in r["groups"]:
            groups[g.pk] += 1
            names[g.pk] = g.name
    return {
        "groups": [(str(pk), names[pk], n) for pk, n in sorted(groups.items(), key=lambda kv: names[kv[0]])],
        "filieres": [(f, Filiere.LABELS.get(f, f), n) for f, n in sorted(filieres.items()) if f],
        "programs": [(c, PROGRAM_LABELS.get(c, c), programs[c]) for c, _ in PROGRAM_CHOICES if programs.get(c)],
    }


# ─── 3. Mes étudiants ─────────────────────────────────────


@login_required
@teacher_required
def students(request):
    all_rows = _student_rows(request.user, my_students(request.user))
    rows = _sort_rows(_filter_rows(all_rows, request.GET), request.GET.get("tri") or "")
    if request.GET.get("format") == "pdf":
        from .data_export import build_students_pdf

        pdf = build_students_pdf(request.user, rows, _filters_label(request.GET))
        response = HttpResponse(pdf, content_type="application/pdf")
        stamp = timezone.localdate().strftime("%Y-%m-%d")
        response["Content-Disposition"] = f'attachment; filename="mes-etudiants-{stamp}.pdf"'
        return response
    params = request.GET.copy()
    params.pop("format", None)
    return render(request, "courses/teacher/students.html", {
        "rows": rows,
        "total": len(all_rows),
        "at_risk_count": sum(1 for r in all_rows if r["support"]["needs_support"]),
        "f": request.GET,
        "querystring": params.urlencode(),
        "followup_choices": StudentFollowUp.Status.choices,
        "cloud": _cloud_data(rows),
        **_filter_choices(all_rows),
    })


def _cloud_data(rows):
    """Points du nuage 3D (mêmes filtres que la liste)."""
    out = []
    for r in rows:
        u, sup = r["user"], r["support"]
        if r["state"][0] == "desactive":
            tone, status = "muted", "Désactivé"
        elif sup["needs_support"]:
            tone, status = "danger", "Besoin d’accompagnement"
        elif r["state"][0] == "inactif":
            tone, status = "warn", "Inactif"
        else:
            tone, status = "success", "Actif"
        out.append({
            "name": u.get_full_name() or u.username,
            "program": r["profile"].get_academic_level_display() if r["profile"] else "",
            "tone": tone, "status": status, "score": sup["score"],
            "absent": r["absent"],
            "followup": r["followup"].get_status_display() if r["followup"] else "",
            "url": reverse("courses:back_student_detail", args=[u.pk]),
        })
    return out


def _filters_label(params):
    parts = []
    if params.get("q"):
        parts.append(f"recherche « {params['q']} »")
    if params.get("filiere"):
        parts.append(f"filière {Filiere.LABELS.get(params['filiere'], params['filiere'])}")
    if params.get("program"):
        parts.append(f"parcours {PROGRAM_LABELS.get(params['program'], params['program'])}")
    labels = {"actif": "actifs", "inactif": "inactifs", "desactive": "désactivés", "absent": "en absence"}
    if params.get("state") in labels:
        parts.append(labels[params["state"]])
    if params.get("support") == "besoin":
        parts.append("besoin d’accompagnement")
    if params.get("suivi"):
        parts.append("sans suivi" if params["suivi"] == "none" else dict(StudentFollowUp.Status.choices).get(params["suivi"], ""))
    return ", ".join(p for p in parts if p) or "tous les étudiants"


# ─── 4. Fiche + suivi personnalisé ────────────────────────

ENCOURAGEMENTS = {
    "bravo": ("👏 Bravo pour vos progrès", "J’ai remarqué vos efforts récents : continuez comme ça !"),
    "relance": (
        "👋 On fait le point ?",
        "Je ne vous ai pas vu(e) sur la plateforme depuis un moment. Tout va bien ? "
        "N’hésitez pas à venir me voir.",
    ),
    "aide": (
        "🤝 Besoin d’un coup de main ?",
        "Si certaines notions vous posent problème, venez me voir : on trouvera une solution ensemble.",
    ),
    "quiz": (
        "📝 Des quiz vous attendent",
        "Vous avez des quiz en attente : prenez quelques minutes pour les passer, cela vous aidera à progresser.",
    ),
}


def _teacher_signature(teacher):
    """Signature ajoutée aux messages (réglable dans Paramètres → Enseignement)."""
    p = get_profile(teacher)
    prefs = UserPreferences.for_user(teacher)
    lines = []
    if prefs.message_signature:
        lines.append(prefs.message_signature)
    if prefs.sign_with_office_hours:
        extra = []
        if p and p.office_hours:
            extra.append(f"Permanences : {p.office_hours}")
        if p and p.office:
            extra.append(f"Bureau : {p.office}")
        if extra:
            lines.append(" · ".join(extra))
    return ("\n" + "\n".join(lines)) if lines else ""


def _set_status(teacher, student, status):
    follow, _ = StudentFollowUp.objects.get_or_create(teacher=teacher, student=student)
    if follow.status != status:
        old = follow.get_status_display()
        follow.status = status
        follow.save()
        FollowUpNote.objects.create(
            teacher=teacher, student=student, kind=FollowUpNote.Kind.STATUS,
            text=f"{old} → {follow.get_status_display()}",
        )
    return follow


@login_required
@teacher_required
def student_detail(request, pk):
    student = _my_student_or_404(request.user, pk)
    me = request.user
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "status":
            status = request.POST.get("status")
            if status in StudentFollowUp.Status.values:
                _set_status(me, student, status)
                messages.success(request, "Statut de suivi mis à jour.")
        elif action == "note":
            text = (request.POST.get("text") or "").strip()[:1000]
            if text:
                FollowUpNote.objects.create(teacher=me, student=student, text=text)
                StudentFollowUp.objects.get_or_create(teacher=me, student=student)
                messages.success(request, "📝 Note privée ajoutée.")
        elif action == "message":
            key = request.POST.get("template") or ""
            custom = (request.POST.get("text") or "").strip()[:800]
            title, body = ENCOURAGEMENTS.get(key, ("💬 Message de votre enseignant", ""))
            body = custom or body
            if body:
                sender = me.get_full_name() or me.username
                Notification.objects.create(
                    recipient=student,
                    title=f"{title} — {sender}",
                    message=body + _teacher_signature(me),
                    level=Notification.Level.SUCCESS if key == "bravo" else Notification.Level.INFO,
                    link=reverse("courses:role_home"),
                )
                FollowUpNote.objects.create(
                    teacher=me, student=student, kind=FollowUpNote.Kind.MESSAGE, text=f"{title} : {body}"
                )
                follow, _ = StudentFollowUp.objects.get_or_create(teacher=me, student=student)
                if follow.status == StudentFollowUp.Status.TO_CONTACT:
                    _set_status(me, student, StudentFollowUp.Status.IN_PROGRESS)
                messages.success(request, f"📩 Message envoyé à {student.get_full_name() or student.username}.")
        elif action == "delete_note":
            FollowUpNote.objects.filter(
                pk=request.POST.get("note"), teacher=me, student=student, kind=FollowUpNote.Kind.NOTE
            ).delete()
        return redirect("courses:back_student_detail", pk=student.pk)

    row = _student_rows(me, [student])[0]
    prefs = UserPreferences.objects.filter(user=student).first()
    attendance, logins_30 = _student_numbers(me, student)
    return render(request, "courses/teacher/student_detail.html", {
        "s": student,
        "row": row,
        "profile": student.profile,
        "prefs": prefs,
        "follow": row["followup"],
        "notes": FollowUpNote.objects.filter(teacher=me, student=student)[:50],
        "status_choices": StudentFollowUp.Status.choices,
        "encouragements": [(k, v[0], v[1]) for k, v in ENCOURAGEMENTS.items()],
        "attendance": attendance,
        "logins_30": logins_30,
        "ai_enabled": teacher_ai.ai_enabled(),
    })


def _student_numbers(teacher, student):
    my_sessions = AttendanceSession.objects.filter(teacher=teacher)
    attendance = {
        "present": AttendanceRecord.objects.filter(session__in=my_sessions, student=student).count(),
        "sessions": my_sessions.count(),
    }
    logins_30 = LoginHistory.objects.filter(
        user=student, event=LoginHistory.Event.LOGIN,
        created_at__gte=timezone.now() - timedelta(days=30),
    ).count()
    return attendance, logins_30


# ─── IA de l'espace enseignant ────────────────────────────


@login_required
@teacher_required
@require_POST
def ai_student_insight(request, pk):
    """Analyse IA d'un de mes étudiants + brouillon de message (JSON)."""
    student = _my_student_or_404(request.user, pk)
    row = _student_rows(request.user, [student])[0]
    attendance, logins_30 = _student_numbers(request.user, student)
    facts = teacher_ai.student_facts(row, attendance, logins_30, absent=row["absent"])
    return JsonResponse(teacher_ai.student_insight(request.user, student, facts))


@login_required
@teacher_required
@permission_required("send_announcements")
@require_POST
def ai_announcement_draft(request):
    """Brouillon d'annonce rédigé par l'IA à partir de quelques mots (JSON)."""
    idea = (request.POST.get("idea") or "").strip()
    if len(idea) < 4:
        return JsonResponse({"error": "Décrivez l’annonce en quelques mots."}, status=400)
    return JsonResponse(teacher_ai.announcement_draft(
        request.user, idea,
        tone=request.POST.get("tone") or "neutre",
        audience=(request.POST.get("audience_label") or "")[:120],
        level=request.POST.get("level") or "info",
    ))


@login_required
@teacher_required
@require_POST
def ai_class_summary(request):
    """Synthèse IA de ma classe pour la page Statistiques (JSON)."""
    ctx = _stats_context(request.user)
    facts = teacher_ai.class_facts(
        ctx["kpi"], ctx["risk"], ctx["chart_attendance"]["data"], ctx["chart_logins"]["data"]
    )
    return JsonResponse(teacher_ai.class_summary(request.user, facts))


# ─── 7. Feuille de présence ───────────────────────────────


@login_required
@teacher_required
@permission_required("manage_attendance")
def attendance_list(request):
    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()[:150]
        kind = request.POST.get("kind") or AttendanceSession.Kind.COURSE
        if not title:
            messages.error(request, "Donnez un intitulé à la séance.")
            return redirect("courses:back_attendance")
        # Une seule séance ouverte à la fois : les cartes scannées vont dans la bonne feuille.
        AttendanceSession.objects.filter(teacher=request.user, closed_at__isnull=True).update(closed_at=timezone.now())
        session = AttendanceSession.objects.create(
            teacher=request.user, title=title,
            kind=kind if kind in AttendanceSession.Kind.values else AttendanceSession.Kind.COURSE,
            room=(request.POST.get("room") or "").strip()[:40],
        )
        messages.success(request, "📋 Séance ouverte : vérifiez les cartes étudiant pour relever la présence.")
        return redirect("courses:back_attendance_detail", pk=session.pk)
    sessions = AttendanceSession.objects.filter(teacher=request.user).annotate(n=Count("records"))
    return render(request, "courses/teacher/attendance_list.html", {
        "sessions": sessions[:50],
        "kinds": AttendanceSession.Kind.choices,
        "open_session": AttendanceSession.open_for(request.user),
    })


CARD_URL_RE = re.compile(r"/carte/verifier/([^/\s?#]+)")


def record_card_presence(teacher, student):
    """Ajoute l'étudiant à la séance ouverte de l'enseignant (après vérification de sa carte)."""
    session = AttendanceSession.open_for(teacher)
    if session is None:
        return None
    rec, created = AttendanceRecord.objects.get_or_create(
        session=session, student=student, defaults={"method": AttendanceRecord.Method.CARD}
    )
    return {"session": session, "created": created, "count": session.records.count()}


@login_required
@teacher_required
@permission_required("manage_attendance")
def attendance_detail(request, pk):
    session = get_object_or_404(AttendanceSession, pk=pk, teacher=request.user)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "close":
            session.closed_at = timezone.now()
            session.save(update_fields=["closed_at"])
            messages.success(request, "Séance clôturée.")
        elif action == "reopen":
            AttendanceSession.objects.filter(teacher=request.user, closed_at__isnull=True).update(closed_at=timezone.now())
            session.closed_at = None
            session.save(update_fields=["closed_at"])
            messages.success(request, "Séance rouverte.")
        elif action == "remove":
            AttendanceRecord.objects.filter(session=session, pk=request.POST.get("record")).delete()
        elif action == "add" and session.is_open:
            student = my_students(request.user).filter(pk=request.POST.get("student")).first()
            if student:
                _, created = AttendanceRecord.objects.get_or_create(
                    session=session, student=student, defaults={"method": AttendanceRecord.Method.MANUAL}
                )
                if created:
                    messages.success(request, f"✅ {student.get_full_name() or student.username} ajouté(e).")
        elif action == "card" and session.is_open:
            from .security_views import check_card_token

            raw = (request.POST.get("token") or "").strip()
            m = CARD_URL_RE.search(raw)
            result = check_card_token(m.group(1) if m else raw)
            if result.get("valid"):
                s = result["student"]
                _, created = AttendanceRecord.objects.get_or_create(
                    session=session, student=s, defaults={"method": AttendanceRecord.Method.CARD}
                )
                name = s.get_full_name() or s.username
                if created:
                    messages.success(request, f"✅ Carte valide : {name} est présent(e).")
                else:
                    messages.info(request, f"{name} est déjà sur la feuille.")
            else:
                messages.error(request, f"❌ {result.get('reason') or 'Carte non valide.'}")
        return redirect("courses:back_attendance_detail", pk=session.pk)

    records = session.records.select_related("student", "student__profile")
    if request.GET.get("format") == "pdf":
        from .data_export import build_attendance_pdf

        response = HttpResponse(build_attendance_pdf(session, records), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="presence-{session.pk}.pdf"'
        return response
    present_ids = set(records.values_list("student_id", flat=True))
    candidates = my_students(request.user).filter(is_active=True).exclude(pk__in=present_ids).order_by("last_name", "first_name")
    total = my_students(request.user).filter(is_active=True).count()
    return render(request, "courses/teacher/attendance_detail.html", {
        "session": session,
        "records": records,
        "candidates": candidates,
        "total": total,
        "rate": round(100 * len(present_ids) / total) if total else 0,
        "amphi": {
            "seats": max(total, len(present_ids)),
            "open": session.is_open,
            "present": [
                {
                    "name": r.student.get_full_name() or r.student.username,
                    "time": timezone.localtime(r.checked_at).strftime("%H:%M"),
                    "card": r.method == AttendanceRecord.Method.CARD,
                    "fresh": (timezone.now() - r.checked_at).total_seconds() < 15,
                }
                for r in records
            ],
        },
    })


@login_required
@teacher_required
def attendance_state(request, pk):
    """Nombre de présents : la page se met à jour quand une carte est vérifiée depuis un téléphone."""
    session = get_object_or_404(AttendanceSession, pk=pk, teacher=request.user)
    return JsonResponse({"count": session.records.count(), "open": session.is_open})


# ─── 8. Annonces groupées ─────────────────────────────────


def _audience_options(teacher, rows):
    opts = [("all", f"Tous mes étudiants ({len(rows)})", [r["user"] for r in rows])]
    choices = _filter_choices(rows)
    for code, label, _ in choices["filieres"]:
        users = [r["user"] for r in rows if PROGRAM_FILIERE.get(r["profile"].academic_level) == code]
        opts.append((f"filiere:{code}", f"Filière {label} ({len(users)})", users))
    for code, label, _ in choices["programs"]:
        users = [r["user"] for r in rows if r["profile"].academic_level == code]
        opts.append((f"program:{code}", f"Parcours {label} ({len(users)})", users))
    for pk, name, _ in choices["groups"]:
        users = [r["user"] for r in rows if pk in [str(g.pk) for g in r["groups"]]]
        opts.append((f"group:{pk}", f"Groupe {name} ({len(users)})", users))
    support = [r["user"] for r in rows if r["support"]["needs_support"]]
    opts.append(("support", f"Étudiants ayant besoin d’accompagnement ({len(support)})", support))
    follow = [r["user"] for r in rows if r["followup"] and r["followup"].status == StudentFollowUp.Status.IN_PROGRESS]
    opts.append(("followup", f"Étudiants en suivi ({len(follow)})", follow))
    return opts


@login_required
@teacher_required
@permission_required("send_announcements")
def announcements(request):
    students_qs = my_students(request.user).filter(is_active=True)
    rows = _student_rows(request.user, students_qs)
    options = _audience_options(request.user, rows)
    if request.method == "POST":
        key = request.POST.get("audience") or ""
        title = (request.POST.get("title") or "").strip()[:150]
        message = (request.POST.get("message") or "").strip()[:1500]
        level = request.POST.get("level") or Notification.Level.INFO
        match = next((o for o in options if o[0] == key), None)
        if not (match and title and message):
            messages.error(request, "Choisissez les destinataires et remplissez le titre et le message.")
        elif not match[2]:
            messages.error(request, "Aucun étudiant dans ce groupe.")
        else:
            if level not in (Notification.Level.INFO, Notification.Level.WARNING, Notification.Level.DEADLINE):
                level = Notification.Level.INFO
            sender = request.user.get_full_name() or request.user.username
            signature = f"\n— {sender}" + _teacher_signature(request.user)
            Notification.objects.bulk_create([
                Notification(
                    recipient=u, title=f"📢 {title}", message=message + signature,
                    level=level, link=reverse("courses:front_notifications"),
                )
                for u in match[2]
            ])
            label = re.sub(r"\s*\(\d+\)$", "", match[1])
            Announcement.objects.create(
                sender=request.user, title=title, message=message,
                audience=label, recipients_count=len(match[2]),
            )
            messages.success(request, f"📢 Annonce envoyée à {len(match[2])} étudiant(s).")
            return redirect("courses:back_announcements")
    return render(request, "courses/teacher/announcements.html", {
        "options": [(k, label, len(users)) for k, label, users in options],
        "history": Announcement.objects.filter(sender=request.user)[:20],
        "levels": [
            (Notification.Level.INFO, "ℹ️ Information"),
            (Notification.Level.WARNING, "⚠️ Important"),
            (Notification.Level.DEADLINE, "⏰ Échéance"),
        ],
        "f": request.POST,
        "default_level": UserPreferences.for_user(request.user).announcement_default_level,
        "ai_enabled": teacher_ai.ai_enabled(),
        "ai_tones": [("neutre", "Neutre"), ("chaleureux", "Chaleureux"), ("urgent", "Urgent")],
    })


# ─── 9. Statistiques ──────────────────────────────────────


def _stats_context(me):
    """Chiffres de la page Statistiques (réutilisés par la synthèse IA)."""
    students_qs = my_students(me)
    rows = _student_rows(me, students_qs)
    active = [r for r in rows if r["state"][0] == "actif"]
    follow = Counter(r["followup"].status for r in rows if r["followup"])

    filieres = Counter(Filiere.LABELS.get(PROGRAM_FILIERE.get(r["profile"].academic_level), "Autre") for r in rows)
    programs = Counter(r["profile"].academic_level for r in rows if r["profile"].academic_level)
    program_order = [c for c, _ in PROGRAM_CHOICES if programs.get(c)]

    # Connexions de mes étudiants sur 8 semaines
    today = timezone.localdate()
    start = today - timedelta(days=today.weekday() + 7 * 7)
    weeks = [start + timedelta(days=7 * i) for i in range(8)]
    logins = Counter()
    for dt in LoginHistory.objects.filter(
        user__in=students_qs, event=LoginHistory.Event.LOGIN,
        created_at__date__gte=start,
    ).values_list("created_at", flat=True):
        d = timezone.localtime(dt).date()
        logins[(d - start).days // 7] += 1

    sessions = list(
        AttendanceSession.objects.filter(teacher=me).annotate(n=Count("records")).order_by("-created_at")[:8]
    )[::-1]
    total_active = students_qs.filter(is_active=True).count()
    rates = [round(100 * s.n / total_active) for s in sessions] if total_active else []

    risk = Counter(r["support"]["tone"] for r in rows)
    return {
        "kpi": {
            "total": len(rows),
            "active": len(active),
            "inactive": sum(1 for r in rows if r["state"][0] == "inactif"),
            "support": sum(1 for r in rows if r["support"]["needs_support"]),
            "absent": sum(1 for r in rows if r["absent"]),
            "to_contact": follow.get(StudentFollowUp.Status.TO_CONTACT, 0),
            "in_progress": follow.get(StudentFollowUp.Status.IN_PROGRESS, 0),
            "resolved": follow.get(StudentFollowUp.Status.RESOLVED, 0),
            "sessions": AttendanceSession.objects.filter(teacher=me).count(),
            "avg_rate": round(sum(rates) / len(rates)) if rates else None,
            "active_pct": round(100 * len(active) / len(rows)) if rows else 0,
        },
        "risk": [
            ("Faible", risk.get("success", 0), "success"),
            ("Modéré", risk.get("warn", 0), "warn"),
            ("Élevé", risk.get("danger", 0), "danger"),
        ],
        "chart_filieres": ({"labels": list(filieres.keys()), "data": list(filieres.values())}),
        "chart_programs": ({
            "labels": [PROGRAM_LABELS.get(c, c) for c in program_order],
            "data": [programs[c] for c in program_order],
        }),
        "chart_logins": ({
            "labels": [w.strftime("%d/%m") for w in weeks],
            "data": [logins.get(i, 0) for i in range(8)],
        }),
        "chart_attendance": ({
            "labels": [f"{s.title[:18]} ({timezone.localtime(s.created_at):%d/%m})" for s in sessions],
            "data": rates,
        }),
        "filieres_table": sorted(filieres.items(), key=lambda kv: -kv[1]),
        "programs_table": [(PROGRAM_LABELS.get(c, c), programs[c]) for c in program_order],
        "sessions_table": list(zip(sessions, rates)),
        "weeks_table": [(w, logins.get(i, 0)) for i, w in enumerate(weeks)],
    }


@login_required
@teacher_required
def stats(request):
    return render(request, "courses/teacher/stats.html", {
        **_stats_context(request.user),
        "ai_enabled": teacher_ai.ai_enabled(),
    })


@login_required
@teacher_required
@require_POST
def quick_status(request, pk):
    """Changement rapide du statut de suivi depuis la liste / l'accompagnement."""
    student = _my_student_or_404(request.user, pk)
    status = request.POST.get("status")
    if status in StudentFollowUp.Status.values:
        _set_status(request.user, student, status)
    nxt = request.POST.get("next") or reverse("courses:back_students")
    from django.utils.http import url_has_allowed_host_and_scheme

    return redirect(nxt if url_has_allowed_host_and_scheme(nxt, {request.get_host()}) else reverse("courses:back_students"))


