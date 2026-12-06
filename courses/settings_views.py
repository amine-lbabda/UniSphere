"""
Paramètres du compte (distincts du profil) :
- 🛡️ sécurité : score de sécurité, mot de passe, Face ID, appareils connectés ;
- 🎨 apparence : thème (clair / étude / automatique), couleur, taille du texte ;
- 🤝 binômes & confidentialité : visibilité dans le matching, invitations,
  présence, disponibilités hebdomadaires (utilisées par le matching) ;
- 📦 mes données : export de toutes ses données (JSON).
"""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.sessions.models import Session
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from . import security
from .models import AccountDeletionRequest, LoginAlert, LoginHistory, StudyPair, UserActivity, UserPreferences, UserProfile
from .roles import get_profile, user_is_admin


def _browser(ua):
    return security.device_label(ua)


def _user_sessions(user):
    """Sessions actives de l'utilisateur (une par appareil / navigateur)."""
    rows = []
    for s in Session.objects.filter(expire_date__gt=timezone.now()):
        data = s.get_decoded()
        if data.get("_auth_user_id") != str(user.pk):
            continue
        icon, label = _browser(data.get("device_ua"))
        rows.append({
            "key": s.session_key,
            "icon": icon,
            "label": label,
            "ip": data.get("device_ip") or "—",
            "since": parse_datetime(data.get("device_since") or ""),
        })
    rows.sort(key=lambda r: r["since"] or timezone.now(), reverse=True)
    return rows


def _security(user, profile, sessions):
    """Score de sécurité 0–100 avec conseils concrets."""
    is_admin = user_is_admin(user)
    week = timezone.now() - timedelta(days=7)
    failed = LoginHistory.objects.filter(
        user=user, event=LoginHistory.Event.FAILED, created_at__gte=week
    ).count()
    checks = [
        {
            "ok": profile.email_verified,
            "label": "Adresse email vérifiée",
            "tip": "Confirmez votre email grâce au lien reçu.",
            "url": reverse("resend_verification"),
        },
        {
            "ok": bool(profile.photo) and bool(profile.phone),
            "label": "Profil complet (photo + téléphone)",
            "tip": "Un profil complet aide l’administration à vous identifier en cas de problème.",
            "url": reverse("courses:profile_edit"),
        } if profile.role == UserProfile.Role.STUDENT and not is_admin else {
            "ok": bool(profile.photo) and bool(profile.phone),
            "label": "Profil administrateur complet (photo + téléphone)",
            "tip": "Les utilisateurs et les autres administrateurs vous identifient plus facilement, et l’on peut vous joindre en cas d’incident.",
            "url": reverse("courses:profile_edit"),
        } if is_admin else {
            "ok": bool(profile.photo and profile.department and profile.specialties and profile.office_hours),
            "label": "Profil professionnel complet",
            "tip": "Ajoutez photo, département, spécialités et permanences : vos étudiants savent qui vous êtes et quand vous trouver.",
            "url": reverse("courses:profile_edit"),
        },
        {
            "ok": failed == 0,
            "label": "Aucune tentative de connexion échouée (7 jours)",
            "tip": f"{failed} tentative(s) échouée(s) : si ce n’était pas vous, changez votre mot de passe.",
            "url": "#password",
        },
        {
            "ok": len(sessions) <= 1,
            "label": "Un seul appareil connecté",
            "tip": f"{len(sessions)} appareils connectés : déconnectez ceux que vous ne reconnaissez pas.",
            "url": "#devices",
        },
    ]
    if is_admin:
        checks.append({
            "ok": len({s["ip"] for s in sessions}) <= 1,
            "label": "Sessions admin depuis un seul réseau",
            "tip": "Votre compte administrateur est ouvert depuis plusieurs réseaux : déconnectez les sessions inutiles.",
            "url": "#devices",
        })
    if profile.can_use_face_login:
        checks.insert(1, {
            "ok": profile.face_login_enabled,
            "label": "Connexion par Face ID activée",
            "tip": "Activez Face ID : plus rapide, et votre mot de passe circule moins.",
            "url": reverse("courses:face_enroll"),
        })
    score = round(100 * sum(c["ok"] for c in checks) / len(checks))
    if score >= 80:
        level, tone = "Excellent", "success"
    elif score >= 50:
        level, tone = "Correct", "warn"
    else:
        level, tone = "À renforcer", "danger"
    return {"score": score, "level": level, "tone": tone, "checks": checks}


@login_required
def settings_page(request):
    from .views import _shell_layout

    user = request.user
    profile = get_profile(user)
    prefs = UserPreferences.for_user(user)
    sessions = _user_sessions(user)
    for s in sessions:
        s["current"] = s["key"] == request.session.session_key
    password_form = PasswordChangeForm(user)
    for f in password_form.fields.values():
        f.widget.attrs["class"] = "form-control"
    is_teacher = profile.role == UserProfile.Role.TEACHER
    is_admin = user_is_admin(user)
    absence_codes = (
        UserPreferences.TEACHER_REASONS if is_teacher
        else UserPreferences.STUDENT_REASONS if profile.is_student
        else UserPreferences.AbsenceReason.values
    )

    if request.method == "POST":
        section = request.POST.get("section")
        if section == "appearance":
            prefs.theme = request.POST.get("theme") if request.POST.get("theme") in UserPreferences.Theme.values else prefs.theme
            prefs.accent = request.POST.get("accent") if request.POST.get("accent") in UserPreferences.Accent.values else prefs.accent
            prefs.text_size = request.POST.get("text_size") if request.POST.get("text_size") in UserPreferences.TextSize.values else prefs.text_size
            prefs.reduce_motion = request.POST.get("reduce_motion") == "on"
            prefs.save()
            messages.success(request, "Apparence enregistrée 🎨")
            return redirect(reverse("courses:settings") + "?theme_saved=1#appearance")
        if section == "privacy" and profile.is_student:
            prefs.matching_visible = request.POST.get("matching_visible") == "on"
            prefs.accept_pair_invites = request.POST.get("accept_pair_invites") == "on"
            prefs.show_presence = request.POST.get("show_presence") == "on"
            prefs.notify_pair_activity = request.POST.get("notify_pair_activity") == "on"
            valid = UserPreferences.valid_slots()
            prefs.availability = sorted({s for s in request.POST.getlist("slots") if s in valid})
            prefs.save()
            messages.success(request, "Préférences de binôme enregistrées 🤝")
            return redirect(reverse("courses:settings") + "#privacy")
        if section == "teaching" and is_teacher:
            from .models import Notification

            prefs.sign_with_office_hours = request.POST.get("sign_with_office_hours") == "on"
            prefs.message_signature = (request.POST.get("message_signature") or "").strip()[:120]
            try:
                hours = int(request.POST.get("attendance_autoclose_hours") or 4)
            except ValueError:
                hours = 4
            prefs.attendance_autoclose_hours = hours if hours in UserPreferences.AUTOCLOSE_CHOICES else 4
            level = request.POST.get("announcement_default_level")
            if level in (Notification.Level.INFO, Notification.Level.WARNING, Notification.Level.DEADLINE):
                prefs.announcement_default_level = level
            prefs.save()
            messages.success(request, "Préférences d’enseignement enregistrées 🎓")
            return redirect(reverse("courses:settings") + "#teaching")
        if section == "admin" and is_admin:
            try:
                per_page = int(request.POST.get("admin_users_per_page") or 12)
            except ValueError:
                per_page = 12
            prefs.admin_users_per_page = per_page if per_page in UserPreferences.PER_PAGE_CHOICES else 12
            prefs.admin_invite_by_default = request.POST.get("admin_invite_by_default") == "on"
            prefs.admin_notify_deletion = request.POST.get("admin_notify_deletion") == "on"
            prefs.admin_notify_lockouts = request.POST.get("admin_notify_lockouts") == "on"
            prefs.save()
            messages.success(request, "Préférences d’administration enregistrées 🛠️")
            return redirect(reverse("courses:settings") + "#admin")
        if section == "accessibility":
            prefs.dyslexia_font = request.POST.get("dyslexia_font") == "on"
            prefs.high_contrast = request.POST.get("high_contrast") == "on"
            prefs.tts_enabled = request.POST.get("tts_enabled") == "on"
            prefs.save()
            messages.success(request, "Accessibilité enregistrée ♿")
            return redirect(reverse("courses:settings") + "#accessibility")
        if section == "absence" and not is_admin:
            from django.utils.dateparse import parse_date

            if request.POST.get("action") == "end":
                prefs.absence_until = None
                prefs.absence_reason = ""
                prefs.absence_message = ""
                prefs.save()
                messages.success(request, "Bon retour parmi nous 👋 Le mode absence est désactivé.")
                return redirect(reverse("courses:settings") + "#absence")
            until = parse_date(request.POST.get("absence_until") or "")
            reason = request.POST.get("absence_reason") or ""
            today = timezone.localdate()
            if not until or until < today or until > today + timedelta(days=365):
                messages.error(request, "Choisissez une date de retour entre aujourd’hui et dans un an.")
            elif reason not in absence_codes:
                messages.error(request, "Choisissez le motif de l’absence.")
            else:
                prefs.absence_until = until
                prefs.absence_reason = reason
                prefs.absence_message = (request.POST.get("absence_message") or "").strip()[:200]
                prefs.save()
                if is_teacher:
                    from .models import AttendanceSession

                    AttendanceSession.objects.filter(teacher=user, closed_at__isnull=True).update(
                        closed_at=timezone.now()
                    )
                messages.success(request, f"🏖️ Mode absence activé jusqu’au {until:%d/%m/%Y}.")
            return redirect(reverse("courses:settings") + "#absence")
        if section == "password":
            password_form = PasswordChangeForm(user, request.POST)
            for f in password_form.fields.values():
                f.widget.attrs["class"] = "form-control"
            if password_form.is_valid():
                password_form.save()
                update_session_auth_hash(request, password_form.user)
                messages.success(
                    request,
                    "Mot de passe modifié ✅ Vos autres appareils ont été déconnectés.",
                )
                return redirect(reverse("courses:settings") + "#password")

    activity_30 = UserActivity.objects.filter(
        user=user, created_at__gte=timezone.now() - timedelta(days=30)
    )
    return render(
        request,
        "courses/front/settings.html",
        {
            "shell_layout": _shell_layout(user),
            "profile": profile,
            "prefs": prefs,
            "sessions": sessions,
            "security": _security(user, profile, sessions),
            "password_form": password_form,
            "days": UserPreferences.DAYS,
            "slots": UserPreferences.SLOTS,
            "themes": UserPreferences.Theme.choices,
            "accents": UserPreferences.Accent.choices,
            "text_sizes": UserPreferences.TextSize.choices,
            "theme_saved": request.GET.get("theme_saved") == "1",
            "footprint": {
                "logins": LoginHistory.objects.filter(user=user, event=LoginHistory.Event.LOGIN).count(),
                "pages_30": activity_30.count(),
                "active_days_30": activity_30.dates("created_at", "day").count(),
                "pairs": StudyPair.for_user(user).count(),
                "member_since": user.date_joined,
                "days": (timezone.now() - user.date_joined).days,
            },
            "recent_logins": LoginHistory.objects.filter(user=user).order_by("-created_at")[:6],
            "alerts": [
                {"a": a, "device": security.device_label(a.user_agent)[1]}
                for a in LoginAlert.objects.filter(user=user)[:5]
            ],
            "absence_reasons": [c for c in UserPreferences.AbsenceReason.choices if c[0] in absence_codes],
            "is_teacher": is_teacher,
            "is_admin": is_admin,
            "admin": _admin_context(user) if is_admin else None,
            "per_page_choices": UserPreferences.PER_PAGE_CHOICES,
            "deletion_request": AccountDeletionRequest.objects.filter(user=user).first(),
            "teaching": _teaching_context(user) if is_teacher else None,
            "autoclose_choices": UserPreferences.AUTOCLOSE_CHOICES,
            "today": timezone.localdate(),
        },
    )


def _admin_context(user):
    from django.contrib.auth import get_user_model

    from .models import AccountLock, AuditLog

    User = get_user_model()
    since = timezone.now() - timedelta(days=30)
    mine = AuditLog.objects.filter(actor=user)
    return {
        "users": User.objects.count(),
        "invitations": User.objects.filter(last_login__isnull=True, password__startswith="!").count(),
        "deletions": AccountDeletionRequest.objects.filter(status=AccountDeletionRequest.Status.PENDING).count(),
        "locked": AccountLock.objects.filter(locked_until__gt=timezone.now()).count(),
        "actions_30": mine.filter(created_at__gte=since).count(),
        "actions": mine.count(),
        "created": mine.filter(action=AuditLog.Action.USER_CREATE).count(),
        "recent": mine.select_related("target")[:5],
    }


def _teaching_context(user):
    from .models import Announcement, AttendanceSession, FollowUpNote, Notification, StudentFollowUp
    from .teacher_views import my_students

    return {
        "students": my_students(user).count(),
        "followed": StudentFollowUp.objects.filter(teacher=user).count(),
        "notes": FollowUpNote.objects.filter(teacher=user, kind=FollowUpNote.Kind.NOTE).count(),
        "sessions": AttendanceSession.objects.filter(teacher=user).count(),
        "announcements": Announcement.objects.filter(sender=user).count(),
        "levels": [
            (Notification.Level.INFO, "ℹ️ Information"),
            (Notification.Level.WARNING, "⚠️ Important"),
            (Notification.Level.DEADLINE, "⏰ Échéance"),
        ],
    }


@login_required
@require_POST
def settings_logout_others(request):
    """Déconnecte tous les autres appareils (garde la session actuelle)."""
    current = request.session.session_key
    removed = 0
    for s in Session.objects.filter(expire_date__gt=timezone.now()).exclude(session_key=current):
        if s.get_decoded().get("_auth_user_id") == str(request.user.pk):
            s.delete()
            removed += 1
    messages.success(
        request,
        f"{removed} autre(s) appareil(s) déconnecté(s)." if removed else "Aucun autre appareil n’était connecté.",
    )
    return redirect(reverse("courses:settings") + "#devices")


@login_required
@require_POST
def settings_logout_device(request):
    key = request.POST.get("key") or ""
    if key and key != request.session.session_key:
        s = Session.objects.filter(session_key=key).first()
        if s and s.get_decoded().get("_auth_user_id") == str(request.user.pk):
            s.delete()
            messages.success(request, "Appareil déconnecté.")
    return redirect(reverse("courses:settings") + "#devices")


@login_required
def settings_export(request):
    """Télécharge toutes mes données personnelles en PDF (droit d'accès)."""
    from .data_export import build_user_data_pdf

    pdf = build_user_data_pdf(request.user)
    stamp = timezone.localtime().strftime("%Y-%m-%d")
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="unisphere-{request.user.username}-donnees-{stamp}.pdf"'
    )
    return response
