
from django.db import transaction
from django.urls import reverse

from collaboration.models import TaskAssignment, ProjectMember, TaskAssignmentEvent
from collaboration.services.task_activity_service import record_task_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def assign_task(task, project_member, requester):

    project = task.project
    if project.archived_at:
        raise ValueError('Un projet archivé ne peut pas être modifié.')

    # Only the group leader can assign tasks
    is_leader = project.group.members.filter(
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Only the group leader can assign tasks.")

    # The member must belong to this project
    if project_member.project_id != project.id:
        raise ValueError("This member does not belong to this project.")

    # The member must still be active in the group
    if project_member.group_member.status != 'active':
        raise ValueError("This member is not active.")

    # Prevent duplicate assignments
    if TaskAssignment.objects.filter(
        task=task,
        project_member=project_member
    ).exists():
        raise ValueError("This member is already assigned to this task.")

    assignment = TaskAssignment.objects.create(
        task=task,
        project_member=project_member
    )
    member_name = project_member.group_member.user.get_username()
    TaskAssignmentEvent.objects.create(task=task, task_title=task.title, member_name=member_name, actor=requester, action='assigned')
    record_task_activity(task, requester, 'assigned', f'Affecté à {member_name}.')
    record_audit_event(
        requester, 'task_assigned', task, f'{requester.get_username()} a attribué {task.title} à {member_name}.',
        new_value={'project_member_id': project_member.pk},
    )
    from collaboration.services.notification_service import create_notification
    create_notification(
        project_member.group_member.user, 'task', f'Tâche attribuée : {task.title}',
        f'{requester.get_username()} vous a attribué cette tâche.', related_object=task,
        related_url=reverse('collaboration:task-detail', args=[task.pk]), event_key=f'task-assignment:{assignment.pk}',
    )
    return assignment


@transaction.atomic
def unassign_task(task, project_member, requester):

    if task.project.archived_at:
        raise ValueError('Un projet archivé ne peut pas être modifié.')

    is_leader = task.project.group.members.filter(
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Only the group leader can unassign tasks.")

    assignment = TaskAssignment.objects.filter(
        task=task,
        project_member=project_member
    ).first()

    if not assignment:
        raise ValueError("This member is not assigned to this task.")

    member_name = assignment.project_member.group_member.user.get_username()
    TaskAssignmentEvent.objects.create(task=task, task_title=task.title, member_name=member_name, actor=requester, action='unassigned')
    record_task_activity(task, requester, 'unassigned', f'Affectation retirée : {member_name}.')
    record_audit_event(
        requester, 'task_unassigned', task, f'{requester.get_username()} a retiré {member_name} de {task.title}.',
        previous_value={'project_member_id': assignment.project_member_id},
    )
    assignment.delete()
