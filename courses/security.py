"""
Sécurité avancée du compte :
- détection des connexions inhabituelles + email « Est-ce bien vous ? » ;
- génération de QR codes (SVG) et adresse du site joignable depuis un téléphone.
"""

import hashlib
import logging
import secrets
import socket

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

log = logging.getLogger("unisphere.mail")



# ─── Outils ───────────────────────────────────────────────


def sha256(value):
    return hashlib.sha256(value.encode()).hexdigest()


def device_label(ua):
    """(icône, « Chrome · Windows ») à partir du User-Agent."""
    ua = (ua or "").lower()
    browser = next(
        (label for key, label in (("edg", "Edge"), ("opr", "Opera"), ("chrome", "Chrome"),
                                  ("firefox", "Firefox"), ("safari", "Safari")) if key in ua),
        "Navigateur",
    )
    system = next(
        (label for key, label in (("android", "Android"), ("iphone", "iPhone"), ("ipad", "iPad"),
                                  ("windows", "Windows"), ("mac os", "macOS"), ("linux", "Linux")) if key in ua),
        "",
    )
    icon = "📱" if any(k in ua for k in ("android", "iphone", "mobile")) else "💻"
    return icon, f"{browser}{' · ' + system if system else ''}"


def qr_svg(data, scale=6):
    """QR code en SVG (à insérer directement dans la page)."""
    import segno

    return segno.make(data, error="m").svg_inline(scale=scale, dark="#1e293b", light="#ffffff", border=2)


def _lan_ip():
    """Adresse IP locale du PC (aucun paquet n'est envoyé)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return None


def site_url_setting():
    """SITE_URL du .env : une adresse fixe, « auto » (IP actuelle du PC) ou vide."""
    return (getattr(settings, "SITE_URL", "") or "").strip().rstrip("/")


def _with_lan_ip(host):
    """« localhost:8000 » → « <IP actuelle du PC>:8000 » (autres adresses inchangées)."""
    name, _, port = (host or "").partition(":")
    if name in ("localhost", "127.0.0.1"):
        ip = _lan_ip()
        if ip:
            return f"{ip}:{port}" if port else ip
    return host


def email_base(scheme, host):
    """
    Début (« http://hôte:port ») des liens envoyés par email.
    - SITE_URL=https://… : adresse fixe (site déployé, tunnel ngrok…) ;
    - SITE_URL=auto : IP ACTUELLE du PC sur le Wi-Fi, recalculée à chaque envoi
      (le lien reste bon quand on change de réseau ; il faut lancer
      « runserver 0.0.0.0:8000 » pour qu'un autre PC puisse l'ouvrir) ;
    - vide : adresse du navigateur, « 127.0.0.1 » devenant « localhost »
      (Outlook met en quarantaine les liens vers 127.0.0.1).
    """
    base = site_url_setting()
    if base.lower() == "auto":
        return f"{scheme}://{_with_lan_ip(host)}"
    if base:
        return base
    host = host or ""
    if host == "127.0.0.1" or host.startswith("127.0.0.1:"):
        host = "localhost" + host[len("127.0.0.1"):]
    return f"{scheme}://{host}"


def public_base(request):
    """
    Adresse du site utilisable depuis un téléphone (QR codes).
    SITE_URL (.env) est prioritaire ; « localhost » est remplacé par l'IP du PC
    sur le réseau local, sinon le téléphone ne pourrait pas joindre le serveur.
    """
    base = site_url_setting()
    if base and base.lower() != "auto":
        return base
    return f"{request.scheme}://{_with_lan_ip(request.get_host())}"


# ─── Connexions inhabituelles ─────────────────────────────


def suspicious_reasons(user, ip, ua):
    """Compare la connexion actuelle aux connexions réussies précédentes."""
    from .models import LoginHistory

    previous = LoginHistory.objects.filter(user=user, event=LoginHistory.Event.LOGIN)
    if not previous.exists():
        return []  # toute première connexion : rien à comparer
    reasons = []
    _, device = device_label(ua)
    known_devices = {device_label(u)[1] for u in previous.values_list("user_agent", flat=True)}
    if device not in known_devices:
        reasons.append(f"Nouvel appareil : {device}")
    if ip and not previous.filter(ip_address=ip).exists():
        reasons.append(f"Nouvelle adresse IP : {ip}")
    hour = timezone.localtime().hour
    if hour < 6:
        night = [h for h in previous.values_list("created_at", flat=True) if timezone.localtime(h).hour < 6]
        if not night:
            reasons.append(f"Heure inhabituelle : {timezone.localtime():%H:%M}")
    return reasons


def send_login_alert(request, user, reasons, ip, ua):
    """Crée l'alerte, prévient dans l'application et envoie l'email « Est-ce bien vous ? »."""
    from .models import LoginAlert, Notification

    token = secrets.token_urlsafe(32)
    alert = LoginAlert.objects.create(
        user=user,
        token_hash=sha256(token),
        reasons=reasons,
        ip_address=ip,
        user_agent=(ua or "")[:300],
        session_key=(request.session.session_key or "") if hasattr(request, "session") else "",
    )
    icon, device = device_label(ua)
    from .auth_views import site_link  # même adresse que les autres emails (pas d'IP brute)

    review_url = site_link(request, reverse("login_alert_review", args=[token]))
    Notification.objects.create(
        recipient=user,
        title="🔔 Nouvelle connexion détectée",
        message=f"{device} · IP {ip or '—'} — " + " ; ".join(reasons),
        level=Notification.Level.WARNING,
        link=reverse("courses:settings") + "#alerts",
    )
    if not user.email:
        return alert
    ctx = {
        "user": user,
        "device": device,
        "icon": icon,
        "ip": ip or "—",
        "when": timezone.localtime(alert.created_at),
        "reasons": reasons,
        "review_url": review_url,
    }
    msg = EmailMultiAlternatives(
        subject="UniSphere — Nouvelle connexion à votre compte : est-ce bien vous ?",
        body=render_to_string("registration/login_alert_email.txt", ctx),
        to=[user.email],
    )
    msg.attach_alternative(render_to_string("registration/login_alert_email.html", ctx), "text/html")
    try:
        msg.send()
        log.info("🔔 Alerte de connexion envoyée à %s", user.email)
    except Exception as exc:  # la connexion ne doit jamais échouer à cause de l'email
        log.error("❌ Alerte de connexion non envoyée à %s : %s", user.email, exc)
    return alert
