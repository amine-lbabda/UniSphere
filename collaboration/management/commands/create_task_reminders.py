from django.core.management.base import BaseCommand

from collaboration.services.task_reminder_service import create_due_meeting_reminders, create_due_task_reminders


class Command(BaseCommand):
    help = 'Generate idempotent in-app notifications for task deadlines, overdue tasks, and upcoming meetings.'

    def add_arguments(self, parser):
        parser.add_argument('--days-ahead', type=int, default=2)

    def handle(self, *args, **options):
        if options['days_ahead'] < 0:
            self.stderr.write('days-ahead must be non-negative')
            return
        created = create_due_task_reminders(days_ahead=options['days_ahead'])
        meeting_reminders = create_due_meeting_reminders()
        self.stdout.write(self.style.SUCCESS(
            f'Recorded {len(created)} task reminders and {len(meeting_reminders)} meeting reminders.'
        ))
