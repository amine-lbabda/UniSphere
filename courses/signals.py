"""Historique des connexions : connexion, échec, déconnexion."""

from django.contrib.auth import get_user_model
from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from . import classes  # noqa: F401 — affectation automatique des étudiants à leur classe
from .models import LoginHistory


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR")
    return ip or None


def _ua(request):
    if request is None:
        return ""
    return (request.META.get("HTTP_USER_AGENT") or "")[:300]


@receiver(user_logged_in)
def record_login(sender, request, user, **kwargs):
    # Comparer AVANT d'enregistrer cette connexion dans l'historique.
    reasons = []
    try:
        from .security import suspicious_reasons

        reasons = suspicious_reasons(user, client_ip(request), _ua(request))
    except Exception:  # la détection ne doit jamais bloquer une connexion
        reasons = []
    try:
        from .admin_tools import clear_failures

        clear_failures(user)
    except Exception:
        pass
    LoginHistory.objects.create(
        user=user,
        username=user.get_username(),
        event=LoginHistory.Event.LOGIN,
        ip_address=client_ip(request),
        user_agent=_ua(request),
    )
    # Mémorise l'appareil dans la session (page Paramètres → « Mes appareils »).
    if request is not None and hasattr(request, "session"):
        from django.utils import timezone

        request.session["device_ua"] = _ua(request)
        request.session["device_ip"] = client_ip(request)
        request.session["device_since"] = timezone.now().isoformat()
    if reasons and request is not None:
        from .security import send_login_alert

        try:
            send_login_alert(request, user, reasons, client_ip(request), _ua(request))
        except Exception:
            pass


@receiver(user_logged_out)
def record_logout(sender, request, user, **kwargs):
    if user is None:
        return
    LoginHistory.objects.create(
        user=user,
        username=user.get_username(),
        event=LoginHistory.Event.LOGOUT,
        ip_address=client_ip(request),
        user_agent=_ua(request),
    )


@receiver(user_login_failed)
def record_failed_login(sender, credentials, request=None, **kwargs):
    username = (credentials or {}).get("username", "")[:150]
    user = get_user_model().objects.filter(username=username).first()
    if user is not None:
        from .admin_tools import register_failure

        register_failure(user, client_ip(request))
    LoginHistory.objects.create(
        user=user,
        username=username,
        event=LoginHistory.Event.FAILED,
        ip_address=client_ip(request),
        user_agent=_ua(request),
    )
