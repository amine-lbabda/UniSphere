
from django.db import transaction
from collaboration.models import TaskAssignment
from collaboration.services.task_activity_service import record_task_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def update_task_status(task, requester, new_status):
    if task.project.archived_at:
        raise ValueError('Un projet archivé ne peut pas être modifié.')

    valid_statuses = [
        'todo',
        'in_progress',
        'review',
        'completed'
    ]

    if new_status not in valid_statuses:
        raise ValueError("L'avancement de la tâche est invalide.")

    # Only an assigned member or the group leader can update progress
    is_leader = task.project.group.members.filter(
        user=requester,
        role='leader',
        status='active'
    ).exists()

    is_assigned = TaskAssignment.objects.filter(
        task=task,
        project_member__group_member__user=requester,
        project_member__group_member__status='active'
    ).exists()

    if not is_leader and not is_assigned:
        raise ValueError(
            "Vous devez être chargé de cette tâche ou responsable du groupe."
        )

    transitions = {
        'todo': {'in_progress'},
        'in_progress': {'todo', 'review', 'completed'},
        'review': {'in_progress', 'completed'},
        'completed': {'in_progress'},
    }
    if new_status != task.status and new_status not in transitions[task.status]:
        raise ValueError('Cette transition de statut n’est pas autorisée.')

    if new_status == 'in_progress' and task.depends_on.exclude(status='completed').exists():
        raise ValueError('Cette tâche est bloquée par une dépendance inachevée.')

    old_status = task.status
    task.status = new_status
    task.save(update_fields=['status', 'updated_at'])
    if old_status != new_status:
        record_task_activity(task, requester, 'status_changed', f'Statut : {task.get_status_display()}.')
        record_audit_event(
            requester, 'task_status_changed', task,
            f'{requester.get_username()} a modifié le statut de la tâche {task.title}.',
            previous_value={'status': old_status},
            new_value={'status': new_status},
        )

    return task
