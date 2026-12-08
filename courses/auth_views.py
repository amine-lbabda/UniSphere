"""
Authentification avancée :
- vérification de l'email ESPRIT à l'inscription (lien envoyé par email) ;
- connexion par reconnaissance faciale (caméra) pour étudiants et enseignants ;
- (le « mot de passe oublié » utilise les vues sécurisées de Django, voir edu_platform/urls.py).

La détection et l'extraction de la signature faciale (vecteur de 128 valeurs)
sont faites dans le navigateur avec face-api.js. Aucune photo n'est envoyée
ni stockée : le serveur compare uniquement les signatures (distance euclidienne).
"""

import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST

from . import face
from .mail_assets import attach_avatar
from .models import LoginHistory, UserProfile
from .roles import get_profile
from .signals import client_ip


def _json_body(request):
    try:
        return json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return {}


# ─── Vérification de l'email ESPRIT ───────────────────────


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    """Jeton signé, invalide dès que l'email est vérifié (usage unique)."""

    key_salt = "unisphere.email-verification"

    def _make_hash_value(self, user, timestamp):
        verified = UserProfile.objects.filter(user=user).values_list(
            "email_verified", flat=True
        ).first()
        return f"{user.pk}{user.email}{verified}{timestamp}"


email_verification_token = EmailVerificationTokenGenerator()

def _attach_avatar(msg):
    attach_avatar(msg, "avatar-wave")


def send_verification_email(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    link = request.build_absolute_uri(
        reverse("verify_email", kwargs={"uidb64": uid, "token": token})
    )
    ctx = {"user": user, "link": link, "hours": settings.PASSWORD_RESET_TIMEOUT // 3600}
    msg = EmailMultiAlternatives(
        subject="UniSphere — Confirmez votre adresse email ESPRIT",
        body=render_to_string("registration/verify_email.txt", ctx),
        to=[user.email],
    )
    msg.attach_alternative(render_to_string("registration/verify_email.html", ctx), "text/html")
    _attach_avatar(msg)
    msg.send()


def _send_confirmation(to, ctx):
    import logging

    log = logging.getLogger("unisphere.mail")
    msg = EmailMultiAlternatives(
        subject="UniSphere — Confirmez votre email ESPRIT pour créer votre compte",
        body=render_to_string("registration/verify_email.txt", ctx),
        to=[to],
    )
    msg.attach_alternative(render_to_string("registration/verify_email.html", ctx), "text/html")
    _attach_avatar(msg)
    try:
        msg.send()
    except Exception as exc:
        log.error("❌ Échec d'envoi de l'email de confirmation à %s : %s", to, exc)
        raise
    log.info(
        "📧 Email de confirmation accepté par %s pour %s", settings.EMAIL_HOST, to
    )


def site_link(request, path):
    """
    Lien absolu pour les emails. SITE_URL (fichier .env) est prioritaire ;
    sinon « 127.0.0.1 » est remplacé par « localhost » : les liens vers une
    adresse IP brute sont souvent mis en quarantaine par Outlook / Microsoft 365.
    """
    base = (getattr(settings, "SITE_URL", "") or "").rstrip("/")
    if base:
        return base + path
    return request.build_absolute_uri(path).replace("://127.0.0.1", "://localhost", 1)


def send_registration_email(request, pending, token):
    """Email envoyé à l'inscription : le compte sera créé au clic sur le lien."""
    link = site_link(request, reverse("confirm_registration", kwargs={"token": token}))
    _send_confirmation(
        pending.email,
        {
            "user": pending,
            "link": link,
            "hours": settings.PASSWORD_RESET_TIMEOUT // 3600,
        },
    )


def confirm_registration(request, token):
    """Clic sur le lien reçu : crée réellement le compte étudiant."""
    from .models import PendingRegistration, assign_modules_for_student

    PendingRegistration.purge_expired()
    pending = PendingRegistration.objects.filter(
        token_hash=PendingRegistration.hash_token(token)
    ).first()
    if pending is None:
        return render(request, "registration/verification_invalid.html", status=400)

    User = get_user_model()
    if User.objects.filter(username__iexact=pending.username).exists() or User.objects.filter(
        email__iexact=pending.email
    ).exists():
        pending.delete_with_photo()
        messages.error(
            request,
            "Un compte avec cet identifiant ou cet email existe déjà. Connectez-vous.",
        )
        return redirect("login")

    user = User(
        username=pending.username,
        email=pending.email,
        first_name=pending.first_name,
        last_name=pending.last_name,
        password=pending.password_hash,  # déjà haché
    )
    user.save()
    profile, _ = UserProfile.objects.get_or_create(user=user)
    profile.role = UserProfile.Role.STUDENT
    profile.academic_level = pending.academic_level
    profile.gender = pending.gender
    profile.phone = pending.phone
    profile.email_verified = True
    if pending.face_descriptor:
        profile.face_descriptor = pending.face_descriptor
        profile.face_enabled_at = timezone.now()
    if pending.photo:
        profile.photo = pending.photo.name  # le fichier est conservé
    profile.save()
    pending.delete()  # sans supprimer la photo, désormais liée au profil
    assign_modules_for_student(user)

    login(request, user, backend="courses.backends.UniSphereBackend")
    request.session.pop("pending_verification_email", None)
    messages.success(
        request,
        f"Email confirmé ✅ Votre compte {user.username} a été créé. Bienvenue sur UniSphere !",
    )
    return redirect("courses:student_dashboard")


def verification_sent(request):
    return render(
        request,
        "registration/verification_sent.html",
        {"email": request.session.get("pending_verification_email", "")},
    )


def verify_email(request, uidb64, token):
    User = get_user_model()
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None
    if user is None or not email_verification_token.check_token(user, token):
        return render(request, "registration/verification_invalid.html", status=400)
    UserProfile.objects.filter(user=user).update(email_verified=True)
    request.session.pop("pending_verification_email", None)
    messages.success(
        request,
        "Adresse email confirmée ✅ Vous pouvez maintenant vous connecter "
        "(mot de passe ou caméra).",
    )
    return redirect("login")


def resend_verification(request):
    if request.method == "POST":
        import secrets

        from .models import PendingRegistration

        email = (request.POST.get("email") or "").strip().lower()
        PendingRegistration.purge_expired()
        pending = PendingRegistration.objects.filter(email__iexact=email).first()
        user = (
            get_user_model()
            .objects.filter(email__iexact=email, profile__email_verified=False)
            .first()
        )
        try:
            if pending:
                token = secrets.token_urlsafe(32)  # nouveau lien, l'ancien devient invalide
                pending.token_hash = PendingRegistration.hash_token(token)
                pending.created_at = timezone.now()
                pending.save(update_fields=["token_hash", "created_at"])
                send_registration_email(request, pending, token)
            elif user:
                send_verification_email(request, user)
        except Exception:
            messages.error(
                request,
                "L’email n’a pas pu être envoyé pour le moment. Réessayez dans quelques minutes.",
            )
            return redirect("resend_verification")
        request.session["pending_verification_email"] = email
        # Même réponse que l'email existe ou non (pas de fuite d'information).
        return redirect("verification_sent")
    return render(request, "registration/resend_verification.html")


# ─── Enrôlement facial (depuis le profil) ─────────────────


@login_required
def face_enroll(request):
    profile = get_profile(request.user)
    if not profile.can_use_face_login:
        messages.error(
            request,
            "La connexion par caméra est réservée aux étudiants et aux enseignants.",
        )
        return redirect("courses:profile")

    if request.method == "POST":
        data = _json_body(request)
        try:
            signature = face.build_enrollment(
                data.get("descriptors"), exclude_user=request.user
            )
        except face.FaceError as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)
        profile.face_descriptor = signature
        profile.face_enabled_at = timezone.now()
        profile.save(update_fields=["face_descriptor", "face_enabled_at"])
        messages.success(request, "Connexion par caméra activée ✅")
        return JsonResponse({"ok": True, "redirect": reverse("courses:profile")})

    from .views import _shell_layout

    return render(
        request,
        "courses/front/face_enroll.html",
        {"profile": profile, "shell_layout": _shell_layout(request.user)},
    )


@login_required
@require_POST
def face_disable(request):
    UserProfile.objects.filter(user=request.user).update(
        face_descriptor=None, face_enabled_at=None
    )
    messages.success(
        request,
        "Connexion par caméra désactivée. Votre signature faciale a été supprimée.",
    )
    return redirect("courses:profile")


# ─── Connexion par caméra ─────────────────────────────────


def _lock_key(username):
    return f"face-fail:{(username or '').lower()}"


def _record_failure(request, user, username):
    LoginHistory.objects.create(
        user=user,
        username=username[:150],
        event=LoginHistory.Event.FAILED,
        ip_address=client_ip(request),
        user_agent=("[caméra] " + request.META.get("HTTP_USER_AGENT", ""))[:300],
    )
    key = _lock_key(username)
    lock_seconds = getattr(settings, "FACE_LOCK_MINUTES", 15) * 60
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, lock_seconds)


def face_login(request):
    if request.user.is_authenticated:
        return redirect("courses:role_home")
    if request.method != "POST":
        return render(request, "registration/face_login.html")

    data = _json_body(request)
    username = (data.get("username") or "").strip()
    descriptor = face.parse_descriptor(data.get("descriptor"))

    if not username or not descriptor:
        return JsonResponse({"ok": False, "error": "Identifiant et visage requis."}, status=400)

    max_failures = getattr(settings, "FACE_MAX_FAILURES", 5)
    if (cache.get(_lock_key(username)) or 0) >= max_failures:
        return JsonResponse(
            {
                "ok": False,
                "error": "Trop de tentatives échouées. Connexion par caméra bloquée "
                f"{getattr(settings, 'FACE_LOCK_MINUTES', 15)} minutes : utilisez votre mot de passe.",
            },
            status=429,
        )

    user = get_user_model().objects.filter(username__iexact=username).first()
    profile = UserProfile.objects.filter(user=user).first() if user else None

    def fail(message, status):
        _record_failure(request, user, username)
        return JsonResponse({"ok": False, "error": message}, status=status)

    if not user or not profile or not profile.face_login_enabled:
        return fail(
            "Aucun visage n’est enregistré pour cet identifiant. Connectez-vous avec "
            "votre mot de passe puis enregistrez votre visage depuis votre profil.",
            400,
        )
    if not profile.can_use_face_login:
        return fail("Connexion par caméra réservée aux étudiants et enseignants.", 403)
    if not user.is_active:
        return fail("Votre compte est désactivé. Veuillez contacter l’administrateur.", 403)
    if not profile.email_verified:
        return fail(
            "Confirmez d’abord votre adresse email ESPRIT grâce au lien reçu par email.",
            403,
        )
    from .admin_tools import active_lock

    if active_lock(user):
        return fail("🔒 Compte temporairement verrouillé : réessayez plus tard ou contactez l’administration.", 423)
    if face.distance(descriptor, profile.face_descriptor) > face.threshold():
        return fail(
            "Visage non reconnu pour cet identifiant. Réessayez ou utilisez votre mot de passe.",
            401,
        )

    cache.delete(_lock_key(username))
    login(request, user, backend="courses.backends.UniSphereBackend")
    messages.success(
        request,
        f"Bienvenue {user.first_name or user.username} — connecté(e) par reconnaissance faciale.",
    )
    return JsonResponse({"ok": True, "redirect": reverse("courses:role_home")})


# ─── Activation d'un compte créé par l'administration ─────
# L'admin crée le compte SANS mot de passe : la personne reçoit un email
# et choisit elle-même son mot de passe (l'admin ne le connaît jamais).

INVITATION_SALT = "unisphere.account-invitation"
INVITATION_DAYS = 7


def invitation_pending(user):
    """Compte créé par l'admin et jamais activé."""
    return not user.has_usable_password() and user.last_login is None


def _invitation_token(user):
    # Le hachage du mot de passe change à l'activation : le lien ne sert qu'une fois.
    from django.core import signing

    return signing.dumps({"u": user.pk, "p": user.password[-12:]}, salt=INVITATION_SALT)


def send_account_invitation(request, user, invited_by=None):
    import logging

    log = logging.getLogger("unisphere.mail")
    link = site_link(request, reverse("activate_account", args=[_invitation_token(user)]))
    profile = get_profile(user)
    ctx = {
        "user": user,
        "link": link,
        "days": INVITATION_DAYS,
        "role": profile.get_role_display() if profile else "",
        "invited_by": (invited_by.get_full_name() or invited_by.username) if invited_by else "L’administration",
    }
    msg = EmailMultiAlternatives(
        subject="UniSphere — Activez votre compte",
        body=render_to_string("registration/account_invitation_email.txt", ctx),
        to=[user.email],
    )
    msg.attach_alternative(render_to_string("registration/account_invitation_email.html", ctx), "text/html")
    try:
        msg.send()
        log.info("📧 Invitation d'activation envoyée à %s", user.email)
        return True
    except Exception as exc:
        log.error("❌ Invitation non envoyée à %s : %s", user.email, exc)
        return False


def activate_account(request, token):
    from django.core import signing

    from .forms import UniSphereSetPasswordForm

    user, reason = None, ""
    try:
        data = signing.loads(token, salt=INVITATION_SALT, max_age=INVITATION_DAYS * 86400)
        user = get_user_model().objects.filter(pk=data["u"]).first()
        if user is None or user.password[-12:] != data["p"] or user.has_usable_password():
            user, reason = None, "used"
        elif not user.is_active:
            user, reason = None, "inactive"
    except signing.SignatureExpired:
        reason = "expired"
    except signing.BadSignature:
        reason = "invalid"

    if user is None:
        return render(request, "registration/account_activate.html", {"reason": reason}, status=400)

    form = UniSphereSetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        UserProfile.objects.filter(user=user).update(email_verified=True)
        login(request, user, backend="courses.backends.UniSphereBackend")
        messages.success(
            request,
            f"Bienvenue {user.first_name or user.username} 🎉 Votre compte est activé. "
            "Pensez à compléter votre profil.",
        )
        return redirect("courses:profile_edit")
    return render(
        request,
        "registration/account_activate.html",
        {"form": form, "invited_user": user, "profile": get_profile(user)},
    )
