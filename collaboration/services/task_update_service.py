
from django.db import transaction
from collaboration.models import GroupMember, ProjectActivity
from collaboration.services.task_activity_service import record_task_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def update_task(
    task,
    requester,
    title=None,
    description=None,
    start_date=None,
    deadline=None,
    priority=None,
    estimated_hours=None,
    actual_hours=None
):
    project = task.project
    if project.archived_at:
        raise ValueError('Un projet archivé ne peut pas être modifié.')

    # Only the active group leader can edit task details
    is_leader = GroupMember.objects.filter(
        group=project.group,
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Seul le responsable du groupe peut modifier les détails des tâches.")

    previous_priority, previous_deadline, previous_title = task.priority, task.deadline, task.title
    if title is not None:
        if not title.strip():
            raise ValueError("Le nom de la tâche ne peut pas être vide.")
        task.title = title.strip()

    if description is not None:
        task.description = description

    if start_date is not None:
        task.start_date = start_date

    if deadline is not None:
        task.deadline = deadline

    if priority is not None:
        valid_priorities = ['low', 'medium', 'high', 'urgent']

        if priority not in valid_priorities:
            raise ValueError("La priorité de la tâche est invalide.")

        task.priority = priority

    if estimated_hours is not None:
        if estimated_hours <= 0:
            raise ValueError("La durée estimée doit être supérieure à zéro.")
        task.estimated_hours = estimated_hours

    if actual_hours is not None and actual_hours < 0:
        raise ValueError('Les heures réelles ne peuvent pas être négatives.')

    if task.deadline < task.start_date:
        raise ValueError("La date limite de la tâche ne peut pas précéder sa date de début.")

    if task.start_date < project.start_date:
        raise ValueError("La tâche ne peut pas commencer avant le projet.")

    if task.deadline > project.deadline:
        raise ValueError("La tâche ne peut pas se terminer après la date limite du projet.")

    task.actual_hours = actual_hours if actual_hours is not None else task.actual_hours
    task.save()
    ProjectActivity.objects.create(project=project, actor=requester, event='task_updated', description=f'Tâche mise à jour : {task.title}')
    record_task_activity(task, requester, 'modified', 'Tâche modifiée.')
    if previous_priority != task.priority:
        record_task_activity(task, requester, 'priority_changed', f'Priorité : {task.get_priority_display()}.')
    if previous_deadline != task.deadline:
        record_task_activity(task, requester, 'deadline_changed', f'Échéance : {task.deadline:%d/%m/%Y}.')
    if previous_title != task.title or previous_priority != task.priority or previous_deadline != task.deadline:
        record_audit_event(
            requester, 'task_modified', task,
            f'{requester.get_username()} a modifié la tâche {task.title}.',
            previous_value={
                'title': previous_title,
                'priority': previous_priority,
                'deadline': previous_deadline.isoformat(),
            },
            new_value={
                'title': task.title,
                'priority': task.priority,
                'deadline': task.deadline.isoformat(),
            },
        )

    return task
