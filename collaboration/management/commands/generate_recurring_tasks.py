from django.core.management.base import BaseCommand

from collaboration.services.task_recurrence_service import generate_recurring_tasks


class Command(BaseCommand):
    help = 'Generate due instances of recurring project tasks idempotently.'

    def add_arguments(self, parser):
        parser.add_argument('--horizon-days', type=int, default=30)

    def handle(self, *args, **options):
        if options['horizon_days'] < 0:
            self.stderr.write('horizon-days must be non-negative')
            return
        created = generate_recurring_tasks(horizon_days=options['horizon_days'])
        self.stdout.write(self.style.SUCCESS(f'Created {len(created)} recurring task(s).'))
