from django.core.management.base import BaseCommand

from courses.smart_features import send_deadline_reminders


class Command(BaseCommand):
    help = "Send deadline notifications for quizzes due within 72 hours."

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours",
            type=int,
            default=72,
            help="Look-ahead window in hours (default: 72).",
        )

    def handle(self, *args, **options):
        n = send_deadline_reminders(within_hours=options["hours"])
        self.stdout.write(self.style.SUCCESS(f"{n} deadline notification(s) created."))
