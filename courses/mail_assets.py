"""Images intégrées aux emails (avatars animés)."""
from email.mime.image import MIMEImage

from django.conf import settings

_EMAIL_IMG_DIR = settings.BASE_DIR / "static" / "img" / "email"


def attach_avatar(msg, name):
    """Joint l'avatar animé ``<name>.gif`` au mail, référencé par ``cid:<name>``.

    Un GIF animé est le seul moyen d'afficher une animation dans Gmail / Outlook
    (pas de JavaScript ni d'animation CSS). En image intégrée, il s'affiche sans
    que la messagerie ait à le télécharger depuis le serveur.
    """
    try:
        data = (_EMAIL_IMG_DIR / f"{name}.gif").read_bytes()
    except OSError:
        return
    img = MIMEImage(data, _subtype="gif")
    img.add_header("Content-ID", f"<{name}>")
    img.add_header("Content-Disposition", "inline", filename=f"{name}.gif")
    msg.mixed_subtype = "related"
    msg.attach(img)
