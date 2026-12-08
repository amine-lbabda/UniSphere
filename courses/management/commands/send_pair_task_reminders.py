from django.core.management.base import BaseCommand

from courses.pair_logic import send_due_reminders


class Command(BaseCommand):
    help = "Rappelle aux binômes les tâches à rendre demain (à planifier une fois par jour)."

    def handle(self, *args, **options):
        n = send_due_reminders()
        self.stdout.write(self.style.SUCCESS(f"{n} rappel(s) de tâche de binôme envoyé(s)."))
