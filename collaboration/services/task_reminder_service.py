from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import Task, TaskReminder


@transaction.atomic
def create_due_task_reminders(*, today=None, days_ahead=2):
    today = today or timezone.localdate()
    tasks = Task.objects.filter(project__archived_at__isnull=True, deadline__gte=today,
        deadline__lte=today + timedelta(days=days_ahead)).exclude(status='completed').select_related('project__group')
    created = []
    for task in tasks:
        recipients = set(task.assignments.filter(project_member__group_member__status='active').values_list(
            'project_member__group_member__user_id', flat=True))
        if not recipients:
            recipients.update(task.project.group.members.filter(role='leader', status='active').values_list('user_id', flat=True))
        for user_id in recipients:
            reminder, was_created = TaskReminder.objects.get_or_create(task=task, recipient_id=user_id,
                deadline=task.deadline, reminder_date=today)
            if was_created:
                created.append(reminder)
                from collaboration.services.notification_service import create_notification
                create_notification(reminder.recipient, 'task', f'Échéance proche : {task.title}',
                    f'Échéance le {task.deadline:%d/%m/%Y}.', related_object=task,
                    related_url=reverse('collaboration:task-detail', args=[task.pk]),
                    event_key=f'task-deadline:{task.pk}:{user_id}:{task.deadline}')

    overdue_tasks = Task.objects.filter(project__archived_at__isnull=True, deadline__lt=today).exclude(
        status='completed').select_related('project__group')
    from collaboration.services.notification_service import create_notification
    for task in overdue_tasks:
        recipients = set(task.assignments.filter(project_member__group_member__status='active').values_list(
            'project_member__group_member__user_id', flat=True))
        if not recipients:
            recipients.update(task.project.group.members.filter(role='leader', status='active').values_list('user_id', flat=True))
        for user_id in recipients:
            create_notification(recipient_id=user_id, category='task',
                title=f'Tâche en retard : {task.title}', description=f'Échéance dépassée le {task.deadline:%d/%m/%Y}.',
                related_object=task, related_url=reverse('collaboration:task-detail', args=[task.pk]),
                event_key=f'task-overdue:{task.pk}:{user_id}:{task.deadline}')
    return created


@transaction.atomic
def create_due_meeting_reminders(*, now=None, hours_ahead=24):
    now = now or timezone.now()
    today = timezone.localdate(now)
    end_date = timezone.localdate(now + timedelta(hours=hours_ahead))
    from collaboration.models import Meeting
    from datetime import datetime
    candidates = Meeting.objects.filter(status='scheduled', date__gte=today, date__lte=end_date).select_related('group', 'project__group')
    from collaboration.services.notification_service import create_notification
    from django.urls import reverse
    created = []
    for meeting in candidates:
        meeting_at = timezone.make_aware(datetime.combine(meeting.date, meeting.start_time), timezone.get_current_timezone())
        if not now <= meeting_at <= now + timedelta(hours=hours_ahead):
            continue
        for attendance in meeting.attendances.filter(status__in=['pending', 'accepted']).select_related('group_member__user'):
            notification, was_created = create_notification(attendance.group_member.user, 'meeting',
                f'Réunion bientôt : {meeting.title}', f'Débute le {meeting.date:%d/%m/%Y} à {meeting.start_time:%H:%M}.',
                related_object=meeting, related_url=reverse('collaboration:meeting-detail', args=[meeting.pk]),
                event_key=f'meeting-reminder:{meeting.pk}:{attendance.group_member_id}:{meeting.date}')
            if was_created:
                created.append(notification)
    return created


REMINDER_INTERVAL_SECONDS = 15 * 60


def run_due_reminders_if_needed():
    """Rappels automatiques (échéances, retards, réunions dans les 24 h) sans tâche planifiée :
    déclenchés au plus une fois par quart d'heure lors d'une visite de l'espace collaboration.
    Les rappels sont idempotents (une notification par événement), un double passage est sans effet."""
    import logging

    from django.conf import settings
    from django.core.cache import cache

    if not getattr(settings, 'COLLAB_AUTO_REMINDERS', True):
        return False
    if not cache.add('collaboration:auto-reminders', 1, REMINDER_INTERVAL_SECONDS):
        return False
    try:
        create_due_task_reminders()
        create_due_meeting_reminders()
    except Exception:  # un rappel raté ne doit jamais casser la page
        logging.getLogger(__name__).exception('Rappels automatiques de collaboration en échec')
    return True
