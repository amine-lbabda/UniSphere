from django.apps import AppConfig


class CoursesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'courses'

    def ready(self):
        from . import signals  # noqa: F401 — connecte l'historique des connexions
        from . import sync  # noqa: F401 — comptes ↔ cours (inscriptions, classes des enseignants)
