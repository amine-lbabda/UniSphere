
from django.db import transaction
from collaboration.models import GroupMember, TaskAttachment
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def delete_project(project, requester):
    # Only the active group leader can delete the project
    is_leader = GroupMember.objects.filter(
        group=project.group,
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Seul le responsable du groupe peut supprimer ce projet.")

    if (
        project.tasks.exists()
        or project.meetings.exists()
        or project.milestones.exists()
        or project.shared_files.exists()
    ):
        raise ValueError(
            "Ce projet contient un historique ou des fichiers. Archivez-le pour préserver ses données."
        )

    record_audit_event(
        requester, 'project_deleted', project,
        f'{requester.get_username()} a supprimé le projet {project.title}.',
        previous_value={'title': project.title, 'status': project.status},
    )
    for attachment in TaskAttachment.objects.filter(task__project=project):
        attachment.file.delete(save=False)

    project.delete()

    return True
