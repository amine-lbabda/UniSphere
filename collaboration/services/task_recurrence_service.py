import calendar
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from collaboration.models import ProjectActivity, Task
from collaboration.services.task_activity_service import record_task_activity


def _next_date(current, frequency):
    if frequency == 'daily':
        return current + timedelta(days=1)
    if frequency == 'weekly':
        return current + timedelta(days=7)
    if frequency == 'monthly':
        year, month = (current.year + (current.month == 12), 1 if current.month == 12 else current.month + 1)
        return current.replace(year=year, month=month, day=min(current.day, calendar.monthrange(year, month)[1]))
    return None


@transaction.atomic
def generate_recurring_tasks(*, today=None, horizon_days=30):
    today = today or timezone.localdate()
    horizon = today + timedelta(days=horizon_days)
    created = []
    sources = Task.objects.filter(recurrence__in=['daily', 'weekly', 'monthly'], original_task__isnull=True,
        project__archived_at__isnull=True).select_related('project')
    for source in sources:
        prior = source.recurrence_instances.order_by('-recurrence_date').values_list('recurrence_date', flat=True).first()
        occurrence = _next_date(prior or source.start_date, source.recurrence)
        duration = max(0, (source.deadline - source.start_date).days)
        while occurrence and occurrence <= horizon:
            due = occurrence + timedelta(days=duration)
            if source.recurrence_end and occurrence > source.recurrence_end:
                break
            if occurrence < source.project.start_date or due > source.project.deadline:
                break
            task, was_created = Task.objects.get_or_create(
                original_task=source, recurrence_date=occurrence,
                defaults={'project': source.project, 'title': source.title, 'description': source.description,
                    'status': 'todo', 'priority': source.priority, 'start_date': occurrence, 'deadline': due,
                    'estimated_hours': source.estimated_hours, 'created_by': source.created_by, 'recurrence': 'none'},
            )
            if was_created:
                task.labels.set(source.labels.all())
                record_task_activity(task, None, 'recurrence_generated', f'Occurrence générée depuis « {source.title} ».')
                ProjectActivity.objects.create(project=source.project, event='recurring_task_generated', description=f'Tâche récurrente créée : {task.title}')
                created.append(task)
            occurrence = _next_date(occurrence, source.recurrence)
    return created
