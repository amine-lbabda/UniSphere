"""
Vues de sécurité avancée :
- vérification d'une alerte de connexion (« C'était moi » / « Ce n'était pas moi ») ;
- carte étudiant numérique avec QR code signé et renouvelé chaque minute.
"""

import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.sessions.models import Session
from django.core import signing
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from . import security
from .models import LoginAlert, UserPreferences, UserProfile
from .roles import get_profile, student_required, user_is_admin, user_is_teacher



# ─── Alerte de connexion inhabituelle ─────────────────────


def login_alert_review(request, token):
    alert = LoginAlert.objects.filter(token_hash=security.sha256(token)).select_related("user").first()
    if alert is None:
        return render(request, "registration/login_alert_review.html", {"invalid": True}, status=404)
    if request.method == "POST" and alert.status == LoginAlert.Status.PENDING:
        if request.POST.get("action") == "block":
            user = alert.user
            # 1) déconnecte tous les appareils
            for s in Session.objects.filter(expire_date__gt=timezone.now()):
                if s.get_decoded().get("_auth_user_id") == str(user.pk):
                    s.delete()
            # 2) mot de passe inutilisable + email de réinitialisation
            user.set_unusable_password()
            user.save(update_fields=["password"])
            form = PasswordResetForm({"email": user.email})
            if form.is_valid():
                try:
                    form.save(
                        request=request,
                        email_template_name="registration/password_reset_email.txt",
                        html_email_template_name="registration/password_reset_email.html",
                        subject_template_name="registration/password_reset_subject.txt",
                    )
                except Exception:
                    pass
            alert.status = LoginAlert.Status.BLOCKED
        else:
            alert.status = LoginAlert.Status.CONFIRMED
        alert.save(update_fields=["status"])
    icon, device = security.device_label(alert.user_agent)
    return render(
        request,
        "registration/login_alert_review.html",
        {"alert": alert, "device": device, "icon": icon},
    )


# ─── Carte étudiant numérique ─────────────────────────────

CARD_SALT = "unisphere.student-card"
CARD_VALIDITY = 120  # secondes : un QR copié / photographié expire vite


def _card_token(user):
    return signing.dumps({"u": user.pk, "n": secrets.token_hex(4)}, salt=CARD_SALT, compress=True)


def _card_payload(request, user):
    url = security.public_base(request) + reverse("verify_student_card", args=[_card_token(user)])
    return {
        "qr": security.qr_svg(url, scale=5),
        "url": url,
        "validity": CARD_VALIDITY,
        "phone_problem": security.phone_access_problem(url),
    }


@login_required
@student_required
def student_card(request):
    profile = get_profile(request.user)
    today = timezone.localdate()
    start = today.year if today.month >= 9 else today.year - 1
    return render(
        request,
        "courses/student/card.html",
        {
            "profile": profile,
            "prefs": UserPreferences.for_user(request.user),
            "academic_year": f"{start}–{start + 1}",
            **_card_payload(request, request.user),
        },
    )


@login_required
@student_required
def student_card_qr(request):
    return JsonResponse(_card_payload(request, request.user))


def check_card_token(token):
    """Vérifie le jeton signé d'une carte étudiant ; renvoie le résultat à afficher."""
    result = {"valid": False}
    try:
        data = signing.loads(token, salt=CARD_SALT, max_age=CARD_VALIDITY)
        student = get_user_model().objects.filter(
            pk=data["u"], profile__role=UserProfile.Role.STUDENT
        ).select_related("profile").first()
        if student:
            prefs = UserPreferences.objects.filter(user=student).first()
            result = {
                "valid": student.is_active,
                "student": student,
                "profile": student.profile,
                "absent": prefs.absence_active if prefs else False,
                "absence_until": prefs.absence_until if prefs else None,
                "reason": "" if student.is_active else "Compte désactivé",
            }
        else:
            result["reason"] = "Étudiant introuvable"
    except signing.SignatureExpired:
        result["reason"] = "QR code expiré : demandez à l’étudiant d’afficher sa carte à nouveau."
    except (signing.BadSignature, KeyError, TypeError):
        result["reason"] = "QR code falsifié ou invalide."
    return result


@login_required
def verify_student_card(request, token):
    if not (user_is_admin(request.user) or user_is_teacher(request.user)):
        return render(request, "courses/student/card_verify.html", {"forbidden": True}, status=403)
    result = check_card_token(token)
    attendance = None
    if result.get("valid"):
        from .teacher_views import record_card_presence

        attendance = record_card_presence(request.user, result["student"])
    return render(
        request,
        "courses/student/card_verify.html",
        {"result": result, "checked_at": timezone.now(), "attendance": attendance},
    )
