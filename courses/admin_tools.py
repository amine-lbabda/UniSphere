"""
Outils d'administration partagés :
- journal d'audit (qui a fait quoi, quand, avec l'avant / après) ;
- verrouillage automatique après trop de mots de passe incorrects ;
- « Se connecter en tant que… » (assistance) ;
- anonymisation d'un compte (données personnelles).
"""

from datetime import timedelta

from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY, get_user_model
from django.utils import timezone

from .models import AccountLock, AuditLog, UserProfile

LOCK_MAX_FAILURES = 5
LOCK_WINDOW = timedelta(minutes=15)
LOCK_DURATION = timedelta(minutes=15)
BACKEND = "courses.backends.UniSphereBackend"


def _label(user):
    if user is None:
        return ""
    return f"{user.get_full_name() or user.username} (@{user.username})"


# ─── Journal d'audit ──────────────────────────────────────


def audit(request, action, summary, target=None, changes=None, actor=None):
    from .signals import client_ip

    if actor is None and request is not None and request.user.is_authenticated:
        actor = request.user
    # Pendant « Se connecter en tant que », l'auteur réel est l'admin.
    imp = impersonator(request) if request is not None else None
    if imp is not None:
        actor = imp
        summary = f"{summary} [en tant que @{request.user.username}]"
    return AuditLog.objects.create(
        actor=actor,
        actor_label=_label(actor) or "Système",
        action=action,
        target=target,
        target_label=_label(target),
        summary=summary[:300],
        changes=changes or {},
        ip_address=client_ip(request) if request is not None else None,
    )


def diff(before, after):
    """{champ: [avant, après]} pour les valeurs qui ont changé."""
    return {k: [before.get(k), after.get(k)] for k in after if before.get(k) != after.get(k)}


def user_snapshot(user):
    p = UserProfile.objects.filter(user=user).first()
    return {
        "Prénom": user.first_name,
        "Nom": user.last_name,
        "Email": user.email,
        "Actif": "Oui" if user.is_active else "Non",
        "Rôle": p.get_role_display() if p else "",
        "Parcours": p.get_academic_level_display() if p and p.academic_level else "",
        "Matricule": p.student_id if p else "",
        "Téléphone": p.phone if p else "",
    }


# ─── Verrouillage après échecs ────────────────────────────


def active_lock(user):
    lock = AccountLock.objects.filter(user=user).first()
    return lock if lock and lock.active else None


def register_failure(user, ip=None):
    """Compte les échecs ; verrouille après LOCK_MAX_FAILURES en LOCK_WINDOW."""
    now = timezone.now()
    lock, _ = AccountLock.objects.get_or_create(
        user=user, defaults={"locked_until": now - timedelta(seconds=1)}
    )
    if lock.active:
        return lock
    if now - lock.locked_at > LOCK_WINDOW:
        lock.failures = 0
        lock.locked_at = now
    lock.failures += 1
    lock.last_ip = ip
    if lock.failures >= LOCK_MAX_FAILURES:
        lock.locked_until = now + LOCK_DURATION
        lock.save()
        audit(None, AuditLog.Action.LOCK,
              f"Compte verrouillé {int(LOCK_DURATION.total_seconds() // 60)} min après "
              f"{lock.failures} mots de passe incorrects", target=user,
              changes={"IP": [None, ip]})
        _notify_lockout(user, lock)
    else:
        lock.save()
    return lock


def _notify_lockout(user, lock):
    """Prévient les admins qui l'ont demandé (Paramètres → Administration)."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q
    from django.urls import reverse

    from .models import Notification, UserProfile

    admins = (
        get_user_model().objects.filter(
            Q(is_superuser=True) | Q(profile__role=UserProfile.Role.ADMIN), is_active=True
        )
        .exclude(pk=user.pk)
        .exclude(preferences__admin_notify_lockouts=False)
        .distinct()
    )
    name = user.get_full_name() or user.username
    for admin in admins:
        Notification.objects.create(
            recipient=admin,
            title="🔒 Compte verrouillé",
            message=f"{name} (@{user.username}) : {lock.failures} mots de passe incorrects"
            + (f" depuis l’IP {lock.last_ip}" if lock.last_ip else "")
            + f". Déverrouillage automatique à {timezone.localtime(lock.locked_until):%H:%M}.",
            level=Notification.Level.WARNING,
            link=reverse("courses:admin_security"),
        )


def clear_failures(user):
    AccountLock.objects.filter(user=user).delete()


# ─── « Se connecter en tant que… » ────────────────────────

IMP_KEY = "impersonator_id"
IMP_HASH = "impersonator_hash"
IMP_SINCE = "impersonation_since"


def impersonator(request):
    if request is None or not hasattr(request, "session"):
        return None
    pk = request.session.get(IMP_KEY)
    if not pk:
        return None
    admin = get_user_model().objects.filter(pk=pk, is_active=True).first()
    if admin is None or admin.get_session_auth_hash() != request.session.get(IMP_HASH):
        return None
    return admin


def can_impersonate(admin, target):
    from .roles import user_is_admin

    return (
        user_is_admin(admin)
        and target.pk != admin.pk
        and target.is_active
        and not target.is_superuser
        and not user_is_admin(target)
    )


def _switch_session(request, user):
    """Change l'utilisateur de la session SANS déclencher les signaux de connexion
    (pas d'entrée d'historique, pas d'alerte « nouvelle connexion », last_login inchangé)."""
    request.session.cycle_key()
    request.session[SESSION_KEY] = str(user.pk)
    request.session[BACKEND_SESSION_KEY] = BACKEND
    request.session[HASH_SESSION_KEY] = user.get_session_auth_hash()
    request.user = user


def start_impersonation(request, target):
    admin = request.user
    _switch_session(request, target)
    request.session[IMP_KEY] = admin.pk
    request.session[IMP_HASH] = admin.get_session_auth_hash()
    request.session[IMP_SINCE] = timezone.now().isoformat()
    AuditLog.objects.create(
        actor=admin, actor_label=_label(admin), action=AuditLog.Action.IMPERSONATE_START,
        target=target, target_label=_label(target),
        summary=f"Connexion en tant que @{target.username} (assistance)",
    )


def stop_impersonation(request):
    admin = impersonator(request)
    target = request.user
    for key in (IMP_KEY, IMP_HASH, IMP_SINCE):
        request.session.pop(key, None)
    if admin is None:
        return None
    _switch_session(request, admin)
    AuditLog.objects.create(
        actor=admin, actor_label=_label(admin), action=AuditLog.Action.IMPERSONATE_STOP,
        target=target, target_label=_label(target),
        summary=f"Retour au compte administrateur (après @{target.username})",
    )
    return admin


# ─── Anonymisation ────────────────────────────────────────


def anonymize_user(user):
    """Supprime les données personnelles mais garde les statistiques (anonymes)."""
    from django.contrib.sessions.models import Session

    from .models import FollowUpNote, LoginAlert, LoginHistory, UserPreferences

    for s in Session.objects.filter(expire_date__gt=timezone.now()):
        if s.get_decoded().get(SESSION_KEY) == str(user.pk):
            s.delete()
    tag = f"anonyme-{user.pk}"
    user.username = tag
    user.first_name = "Utilisateur"
    user.last_name = "anonymisé"
    user.email = f"{tag}@anonyme.invalid"
    user.is_active = False
    user.set_unusable_password()
    user.save()
    p = UserProfile.objects.filter(user=user).first()
    if p:
        if p.photo:
            p.photo.delete(save=False)
        for field in ("phone", "student_id", "skills", "interests", "bio", "specialties", "office", "office_hours"):
            setattr(p, field, "")
        p.face_descriptor = None
        p.face_enabled_at = None
        p.gender = ""
        p.save()
    LoginHistory.objects.filter(user=user).update(username=tag, ip_address=None, user_agent="")
    LoginHistory.objects.filter(username__iexact=user.email).update(username=tag)
    LoginAlert.objects.filter(user=user).delete()
    FollowUpNote.objects.filter(student=user).delete()
    UserPreferences.objects.filter(user=user).update(absence_message="", message_signature="", availability=[])
    AccountLock.objects.filter(user=user).delete()
    return user
