
from django.db import transaction
from collaboration.models import Decision, GroupMember, ProjectActivity
from collaboration.services.task_activity_service import record_task_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def delete_task(task, requester):
    project = task.project
    if project.archived_at:
        raise ValueError('Un projet archivé ne peut pas être modifié.')

    # Only the active group leader can delete tasks
    is_leader = GroupMember.objects.filter(
        group=project.group,
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Seul le responsable du groupe peut supprimer des tâches.")

    if (
        task.subtasks.exists()
        or task.dependents.exists()
        or task.source_meeting_id
        or Decision.objects.filter(converted_task=task).exists()
    ):
        raise ValueError('Cette tâche est liée à des tâches ou décisions. Retirez les dépendances avant de la supprimer.')

    title = task.title
    record_task_activity(task, requester, 'deleted', 'Tâche supprimée.')
    record_audit_event(
        requester, 'task_deleted', task,
        f'{requester.get_username()} a supprimé la tâche {title}.',
        previous_value={'title': title, 'status': task.status, 'deadline': task.deadline.isoformat()},
    )
    for attachment in task.attachments.all():
        attachment.file.delete(save=False)
    task.delete()
    ProjectActivity.objects.create(project=project, actor=requester, event='task_deleted', description=f'Tâche supprimée : {title}')

    return True
