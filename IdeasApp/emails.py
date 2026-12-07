import logging

from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)


def send_idea_confirmation(idea):
    """Envoie l'e-mail de confirmation à l'auteur. Retourne True si envoyé."""
    author = idea.author
    if not author.email:
        return False

    date = timezone.localtime(idea.created_at).strftime('%d/%m/%Y à %H:%M')
    subject = f"UniSphere – Votre {idea.get_type_display().lower()} a bien été enregistrée"
    message = (
        f"Bonjour {author.get_full_name() or author.username},\n\n"
        f"Nous confirmons l'enregistrement de votre {idea.get_type_display().lower()} :\n\n"
        f"  Titre : {idea.title}\n"
        f"  Type : {idea.get_type_display()}\n"
        f"  Statut : {idea.get_status_display()}\n"
        f"  Soumise le : {date}\n\n"
        "Elle sera examinée par l'administration. Vous pouvez suivre son statut "
        "depuis la rubrique « Mes idées ».\n\n"
        "Cordialement,\nL'équipe UniSphere"
    )
    try:
        send_mail(subject, message, None, [author.email], fail_silently=False)
        return True
    except Exception:
        logger.exception("Échec de l'envoi de l'e-mail de confirmation")
        return False