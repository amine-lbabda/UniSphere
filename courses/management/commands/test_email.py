"""Teste l'envoi d'emails : python manage.py test_email adresse@esprit.tn"""

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Envoie un email de test pour vérifier la configuration du fichier .env"

    def add_arguments(self, parser):
        parser.add_argument("destinataire", help="Adresse qui doit recevoir l'email de test")
        parser.add_argument(
            "--lien",
            action="store_true",
            help="Inclut un lien comme dans l'email de confirmation (test du filtre anti-spam)",
        )

    def handle(self, *args, **options):
        to = options["destinataire"]
        if settings.EMAIL_BACKEND.endswith("console.EmailBackend"):
            raise CommandError(
                "Aucun serveur email configuré : le fichier .env est absent ou contient encore "
                "les valeurs d'exemple. Ouvrez-le (notepad .env) et remplacez "
                "EMAIL_HOST_USER par votre vraie adresse Gmail et EMAIL_HOST_PASSWORD par "
                "votre mot de passe d'application Gmail (16 lettres, sans espaces)."
            )
        self.stdout.write(
            f"Serveur : {settings.EMAIL_HOST}:{settings.EMAIL_PORT} · "
            f"compte : {settings.EMAIL_HOST_USER} · expéditeur : {settings.DEFAULT_FROM_EMAIL}"
        )
        try:
            body = "Si vous lisez ce message, l'envoi d'emails UniSphere fonctionne ✅"
            if options["lien"]:
                from courses.security import email_base

                base = email_base("http", "localhost:8000")
                body += "\n\nLien de test (comme l'email de confirmation) : " + base + "/connexion/"
            send_mail("UniSphere — email de test", body, None, [to])
        except Exception as exc:
            name = exc.__class__.__name__
            hint = ""
            host = (getattr(settings, "EMAIL_HOST", "") or "").lower()
            microsoft = "office365" in host or "outlook" in host
            if name in ("SMTPAuthenticationError", "SMTPServerDisconnected") and microsoft:
                hint = (
                    " → Microsoft a refusé l'identification par mot de passe (erreur 5.7.139 / 5.7.3). "
                    "Sur un compte d'école ou d'entreprise (Microsoft 365), l'envoi SMTP par mot de passe "
                    "est désactivé par l'administrateur ou par Microsoft : changer de mot de passe n'y fera "
                    "rien. Utilisez Brevo ou Gmail pour ENVOYER (les étudiants reçoivent quand même l'email "
                    "dans leur boîte Outlook @esprit.tn), ou demandez à l'administrateur d'activer "
                    "« SMTP authentifié » pour ce compte."
                )
            elif name in ("SMTPAuthenticationError", "SMTPServerDisconnected"):
                hint = (
                    " → Gmail a refusé l'identification. Vérifiez : 1) EMAIL_HOST_USER = votre "
                    "adresse Gmail complète ; 2) EMAIL_HOST_PASSWORD = un mot de passe "
                    "d'APPLICATION (myaccount.google.com/apppasswords), pas votre mot de passe "
                    "Gmail, écrit sans espaces ; 3) la validation en deux étapes est activée."
                )
            elif name in ("TimeoutError", "ConnectionRefusedError", "gaierror", "OSError"):
                hint = " → Connexion impossible : vérifiez internet, ou un pare-feu / réseau qui bloque le port 587."
            raise CommandError(f"Échec de l'envoi : {name} — {exc}{hint}")
        self.stdout.write(self.style.SUCCESS(f"Email de test envoyé à {to} ✅ (vérifiez aussi le courrier indésirable)"))
