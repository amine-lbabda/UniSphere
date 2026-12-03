"""Test the configured OpenAI-compatible LLM (e.g. Groq free tier)."""

from django.conf import settings
from django.core.management.base import BaseCommand

from courses.llm import chat_json, llm_configured


class Command(BaseCommand):
    help = "Vérifie la connexion LLM (OPENAI_API_KEY / BASE_URL / MODEL)"

    def handle(self, *args, **options):
        self.stdout.write(f"BASE_URL = {settings.OPENAI_BASE_URL}")
        self.stdout.write(f"MODEL    = {settings.OPENAI_MODEL}")
        key = settings.OPENAI_API_KEY
        self.stdout.write(
            f"API_KEY  = {'(vide)' if not key else key[:7] + '…' + key[-4:]}"
        )
        if not llm_configured():
            self.stderr.write(
                self.style.ERROR(
                    "Aucune clé. Créez un fichier .env (voir .env.example) "
                    "avec OPENAI_API_KEY=…"
                )
            )
            return

        result = chat_json(
            'Réponds uniquement en JSON: {"ok": true, "provider": "nom"}',
            "Confirme que tu fonctionnes pour UniSphere.",
            temperature=0.1,
        )
        if result:
            self.stdout.write(self.style.SUCCESS(f"OK — réponse: {result}"))
        else:
            err = getattr(chat_json, "last_error", "erreur inconnue")
            self.stderr.write(self.style.ERROR(f"Échec LLM: {err}"))
