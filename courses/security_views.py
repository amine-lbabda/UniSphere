"""
Vues de sécurité avancée :
- vérification d'une alerte de connexion (« C'était moi » / « Ce n'était pas moi ») ;
- carte étudiant numérique avec QR code signé et renouvelé chaque minute.
"""

import time

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.sessions.models import Session
from django.core import signing
from django.utils import http as base36
from django.utils.crypto import constant_time_compare, salted_hmac
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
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


def _card_mac(pk36, ts36):
    return salted_hmac(CARD_SALT, f"{pk36}.{ts36}").hexdigest()[:16]


def _card_token(user, now=None):
    """Jeton COURT (≈ 25 caractères) : « id.horodatage.signature ».
    Un QR code peu dense se scanne sans problème avec l'appareil photo d'un téléphone."""
    pk36 = base36.int_to_base36(user.pk)
    ts36 = base36.int_to_base36(int(now if now is not None else time.time()))
    return f"{pk36}.{ts36}.{_card_mac(pk36, ts36)}"


def _read_card_token(token):
    """Renvoie l'id de l'étudiant ; lève BadSignature / SignatureExpired."""
    try:
        pk36, ts36, mac = token.split(".")
        pk, ts = base36.base36_to_int(pk36), base36.base36_to_int(ts36)
    except ValueError as exc:
        raise signing.BadSignature("format") from exc
    if not constant_time_compare(mac, _card_mac(pk36, ts36)):
        raise signing.BadSignature("signature")
    age = time.time() - ts
    if age > CARD_VALIDITY:
        raise signing.SignatureExpired("expiré")
    if age < -30:
        raise signing.BadSignature("date")
    return pk


def card_qr_svg(url):
    import segno

    return segno.make(url, error="m").svg_inline(scale=8, dark="#000000", light="#ffffff", border=4, omitsize=True)


def _card_payload(request, user):
    url = security.public_base(request) + reverse("verify_student_card", args=[_card_token(user)])
    return {
        # Noir sur blanc + marge de 4 modules (norme QR) : lisible par l'appareil photo d'un téléphone
        "qr": card_qr_svg(url),
        "url": url,
        "validity": CARD_VALIDITY,
    }


def _card_context(request, card_user, *, layout, qr_url, back=None):
    today = timezone.localdate()
    start = today.year if today.month >= 9 else today.year - 1
    return {
        "card_user": card_user,
        "profile": get_profile(card_user),
        "prefs": UserPreferences.for_user(card_user),
        "academic_year": f"{start}–{start + 1}",
        "base_layout": layout,
        "qr_url": qr_url,
        "back": back,
        **_card_payload(request, card_user),
    }


@login_required
@student_required
def student_card(request):
    return render(
        request,
        "courses/student/card.html",
        _card_context(
            request, request.user, layout="layouts/student.html", qr_url=reverse("courses:student_card_qr")
        ),
    )


def _admin_card_student(request, pk):
    """Étudiant dont l'admin consulte la carte (403 pour les autres rôles)."""
    if not user_is_admin(request.user):
        raise PermissionDenied
    student = get_object_or_404(get_user_model(), pk=pk)
    if get_profile(student).role != UserProfile.Role.STUDENT:
        raise Http404("Cet utilisateur n’a pas de carte étudiant.")
    return student


@login_required
def admin_student_card(request, pk):
    """Carte étudiant d'un étudiant, vue par l'administration (même carte que l'étudiant)."""
    student = _admin_card_student(request, pk)
    return render(
        request,
        "courses/student/card.html",
        _card_context(
            request,
            student,
            layout="layouts/admin.html",
            qr_url=reverse("courses:admin_student_card_qr", args=[student.pk]),
            back=reverse("courses:admin_user_detail", args=[student.pk]),
        ),
    )


@login_required
def admin_student_card_qr(request, pk):
    return JsonResponse(_card_payload(request, _admin_card_student(request, pk)))


@login_required
def card_scanner(request):
    """Scanner de carte étudiant (caméra ou photo du QR code), pour tous les rôles."""
    if user_is_admin(request.user):
        back = reverse("courses:admin_users")
    elif user_is_teacher(request.user):
        back = reverse("courses:back_attendance")
    else:
        back = reverse("courses:student_card")
    return render(request, "courses/student/card_scanner.html", {"back": back})


@login_required
@student_required
def student_card_qr(request):
    return JsonResponse(_card_payload(request, request.user))


def _card_result(student):
    prefs = UserPreferences.objects.filter(user=student).first()
    return {
        "valid": student.is_active,
        "student": student,
        "profile": student.profile,
        "absent": prefs.absence_active if prefs else False,
        "absence_until": prefs.absence_until if prefs else None,
        "reason": "" if student.is_active else "Compte désactivé",
    }


def check_card_token(token):
    """Vérifie le jeton signé d'une carte étudiant ; renvoie le résultat à afficher."""
    result = {"valid": False}
    try:
        student = get_user_model().objects.filter(
            pk=_read_card_token(token), profile__role=UserProfile.Role.STUDENT
        ).select_related("profile").first()
        if student:
            result = _card_result(student)
        else:
            result["reason"] = "Étudiant introuvable"
    except signing.SignatureExpired:
        result["reason"] = "QR code expiré : demandez à l’étudiant d’afficher sa carte à nouveau."
    except (signing.BadSignature, KeyError, TypeError):
        result["reason"] = "QR code falsifié ou invalide."
    return result


PENDING_SCAN_KEY = "card_scan"
PENDING_SCAN_MAX_AGE = 600  # 10 min pour se connecter sur le téléphone après le scan


def verify_student_card(request, token):
    """Adresse contenue dans le QR code de la carte (scannée avec n'importe quel téléphone)."""
    result = check_card_token(token)
    if not request.user.is_authenticated:
        # Téléphone pas encore connecté : la carte est vérifiée MAINTENANT (le QR expire vite),
        # puis le profil s'ouvre juste après la connexion.
        if not result.get("valid"):
            return render(
                request,
                "courses/student/card_verify.html",
                {"result": {"valid": False, "reason": result.get("reason") or "Carte non valide"},
                 "checked_at": timezone.now()},
            )
        request.session[PENDING_SCAN_KEY] = {"u": result["student"].pk, "at": int(time.time())}
        messages.info(request, "🪪 Carte étudiant scannée : connectez-vous pour ouvrir le profil.")
        return redirect(f"{reverse('login')}?next={reverse('card_scan_resume')}")
    return _open_card(request, result)


@login_required
def card_scan_resume(request):
    """Après la connexion : ouvre le profil de la carte scannée juste avant."""
    pending = request.session.pop(PENDING_SCAN_KEY, None)
    if not pending or time.time() - pending.get("at", 0) > PENDING_SCAN_MAX_AGE:
        messages.error(request, "Scan expiré : scannez à nouveau la carte étudiant.")
        return redirect("courses:role_home")
    student = get_user_model().objects.filter(
        pk=pending.get("u"), profile__role=UserProfile.Role.STUDENT
    ).select_related("profile").first()
    if not student:
        messages.error(request, "Étudiant introuvable.")
        return redirect("courses:role_home")
    return _open_card(request, _card_result(student))


def _open_card(request, result):
    """Ouvre le profil de l'étudiant scanné selon le rôle de la personne connectée."""
    if not (user_is_admin(request.user) or user_is_teacher(request.user)):
        # Un étudiant peut scanner SA propre carte : son profil s'ouvre.
        own = result.get("student") is not None and result["student"].pk == request.user.pk
        if own and result.get("valid") and request.GET.get("verifier") != "1":
            messages.success(request, "✅ Votre carte étudiant est valide : voici votre profil.")
            return redirect("courses:profile")
        if own:
            return render(request, "courses/student/card_verify.html", {"result": result, "checked_at": timezone.now()})
        return render(request, "courses/student/card_verify.html", {"forbidden": True}, status=403)
    attendance = None
    if result.get("valid"):
        from .teacher_views import my_students, record_card_presence

        student = result["student"]
        attendance = record_card_presence(request.user, student)
        # Carte valide : on ouvre directement le profil de l'étudiant
        # (?verifier=1 garde l'ancienne page de vérification seule).
        if request.GET.get("verifier") != "1":
            if user_is_admin(request.user):
                target = reverse("courses:admin_user_detail", args=[student.pk])
            elif my_students(request.user).filter(pk=student.pk).exists():
                target = reverse("courses:back_student_detail", args=[student.pk])
            else:
                target = None  # pas un de ses étudiants : identité seulement
            if target:
                name = student.get_full_name() or student.username
                text = f"✅ Carte étudiant vérifiée : {name} ({student.username})."
                if result.get("absent"):
                    text += " ⚠️ Mode absence activé."
                if attendance:
                    text += (
                        f" 📋 {'Ajouté(e) à' if attendance['created'] else 'Déjà sur'} la feuille de présence "
                        f"« {attendance['session'].title} » ({attendance['count']} présent"
                        f"{'s' if attendance['count'] > 1 else ''})."
                    )
                messages.success(request, text)
                return redirect(target)
    return render(
        request,
        "courses/student/card_verify.html",
        {"result": result, "checked_at": timezone.now(), "attendance": attendance},
    )
