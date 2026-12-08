
from django.db import transaction
from collaboration.models import Task, ProjectMember, GroupMember, ProjectActivity
from collaboration.services.task_activity_service import record_task_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def create_task(
    project,
    requester,
    title,
    description,
    start_date,
    deadline,
    priority='medium',
    estimated_hours=None
):
    if project.archived_at:
        raise ValueError('Un projet archivé ne peut pas recevoir de nouvelles tâches.')
    # The requester must be an active member of the project group
    membership = GroupMember.objects.filter(
        group=project.group,
        user=requester,
        status='active'
    ).first()

    if not membership:
        raise ValueError("Vous devez être membre actif du groupe pour créer des tâches.")

    # Validate title
    if not title or not title.strip():
        raise ValueError("Le nom de la tâche ne peut pas être vide.")

    # Validate dates
    if deadline < start_date:
        raise ValueError("La date limite de la tâche ne peut pas précéder sa date de début.")

    if start_date < project.start_date or deadline > project.deadline:
        raise ValueError("Les dates de la tâche doivent être comprises dans la période du projet.")

    # Validate priority
    valid_priorities = ['low', 'medium', 'high', 'urgent']
    if priority not in valid_priorities:
        raise ValueError("La priorité de la tâche est invalide.")

    if estimated_hours is not None and estimated_hours <= 0:
        raise ValueError("La durée estimée doit être supérieure à zéro.")

    task = Task.objects.create(
        project=project,
        title=title.strip(),
        description=description,
        start_date=start_date,
        deadline=deadline,
        priority=priority,
        estimated_hours=estimated_hours,
        created_by=requester
    )
    ProjectActivity.objects.create(project=project, actor=requester, event='task_created', description=f'Tâche créée : {task.title}')
    record_task_activity(task, requester, 'created', 'Tâche créée.')
    record_audit_event(
        requester, 'task_created', task, f'{requester.get_username()} a créé la tâche {task.title}.',
        new_value={'status': task.status, 'priority': task.priority, 'deadline': task.deadline.isoformat()},
    )
    return task
