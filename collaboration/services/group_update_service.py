
from django.db import transaction
from collaboration.models import Group, GroupMember
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def update_group(
    group,
    requester,
    name=None,
    description=None,
    max_members=None
):
    group = Group.objects.select_for_update().get(pk=group.pk)
    # Only the active group leader can update the group
    is_leader = GroupMember.objects.filter(
        group=group,
        user=requester,
        role='leader',
        status='active'
    ).exists()

    if not is_leader:
        raise ValueError("Seul le responsable du groupe peut le modifier.")

    if group.status in ('closed', 'archived') or group.archived_at:
        raise ValueError("Un groupe fermé ou archivé ne peut pas être modifié.")

    name_changed = name is not None and group.name != name.strip()
    description_changed = description is not None and group.description != description
    max_members_changed = max_members is not None and group.max_members != max_members
    previous_value = {
        'name': group.name,
        'description_changed': description_changed,
        'max_members': group.max_members,
    }

    if name is not None:
        if not name.strip():
            raise ValueError("Le nom du groupe ne peut pas être vide.")
        group.name = name.strip()

    if description is not None:
        group.description = description

    if max_members is not None:
        if max_members < 1:
            raise ValueError("Le nombre maximal de membres doit être au moins égal à 1.")

        active_count = group.members.filter(status='active').count()

        if max_members < active_count:
            raise ValueError(
                "Le nombre maximal ne peut pas être inférieur au nombre actuel de membres actifs."
            )

        group.max_members = max_members

        group.status = 'full' if active_count >= max_members else 'open'

    group.save()
    record_audit_event(
        requester, 'group_modified', group,
        f'{requester.get_username()} a modifié les paramètres du groupe {group.name}.',
        previous_value=previous_value,
        new_value={
            'name': group.name,
            'name_changed': name_changed,
            'description_changed': description_changed,
            'max_members_changed': max_members_changed,
            'max_members': group.max_members,
        },
    )

    return group
