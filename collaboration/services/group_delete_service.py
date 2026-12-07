
from django.db import transaction
from collaboration.models import GroupMember, Project, TeamContract
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def delete_group(group, requester):
    # Only the active group leader can delete the group
    is_leader = GroupMember.objects.filter(
        group=group,
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Seul le responsable du groupe peut supprimer ce groupe.")

    if (
        Project.objects.filter(group=group).exists()
        or group.meetings.exists()
        or group.shared_files.exists()
        or group.discussions.exists()
        or TeamContract.objects.filter(group=group).exists()
    ):
        raise ValueError(
            "Ce groupe contient un historique ou des fichiers. Archivez-le pour préserver ses données."
        )

    record_audit_event(
        requester, 'group_deleted', group,
        f'{requester.get_username()} a supprimé le groupe {group.name}.',
        previous_value={'name': group.name, 'status': group.status},
        group=group,
    )
    group.delete()

    return True
