
from django.db import transaction
from collaboration.models import Group, GroupMember
from collaboration.services.group_activity_service import record_group_activity
from collaboration.services.audit_service import record_audit_event


def _locked_group(group):
    return Group.objects.select_for_update().get(pk=group.pk)


def _assert_mutable(group):
    if group.status == 'archived' or group.archived_at:
        raise ValueError("Un groupe archivé ne peut pas être modifié.")


def _sync_capacity(group):
    if group.status in ('closed', 'archived') or group.archived_at:
        return
    count = group.members.filter(status='active').count()
    expected = 'full' if count >= group.max_members else 'open'
    if group.status != expected:
        group.status = expected
        group.save(update_fields=['status'])


@transaction.atomic
def add_member(group, user, requester=None):
    group = _locked_group(group)
    _assert_mutable(group)
    if requester is None or not GroupMember.objects.filter(
        group=group, user=requester, role='leader', status='active'
    ).exists():
        raise ValueError("Seul le leader actif peut ajouter directement un membre.")
    if group.status == 'closed':
        raise ValueError("Ce groupe est fermé.")
    if group.members.filter(status='active').count() >= group.max_members:
        _sync_capacity(group)
        raise ValueError("Ce groupe est complet.")

    # Check if the user is already an active member
    existing_member = GroupMember.objects.filter(
        group=group,
        user=user,
        status='active'
    ).first()

    if existing_member:
        raise ValueError("Cet utilisateur est déjà membre du groupe.")

    # Rejoin an existing row instead of violating the group/user uniqueness.
    member = GroupMember.objects.filter(group=group, user=user).first()
    previous_value = (
        {'status': member.status, 'role': member.role}
        if member else {}
    )
    if member:
        member.role = 'member'
        member.status = 'active'
        member.save(update_fields=['role', 'status'])
    else:
        member = GroupMember.objects.create(
            group=group, user=user, role='member', status='active'
        )

    _sync_capacity(group)
    record_group_activity(
        group, 'member_joined', f'{requester.get_username()} a ajouté {user.get_username()} au groupe.',
        actor=requester, subject=user,
    )
    record_audit_event(
        requester, 'membership_added', member,
        f'{requester.get_username()} a ajouté {user.get_username()} au groupe.',
        previous_value=previous_value,
        new_value={'status': member.status, 'role': member.role},
    )

    return member


@transaction.atomic
def remove_member(group, user, requester):
    group = _locked_group(group)
    _assert_mutable(group)
    # Find the member
    member = GroupMember.objects.filter(
        group=group,
        user=user,
        status='active'
    ).first()

    if not member:
        raise ValueError("Cette personne n’est pas membre actif du groupe.")

    # Only the leader can remove another member
    requester_membership = GroupMember.objects.filter(
        group=group,
        user=requester,
        status='active',
        role='leader'
    ).first()

    if not requester_membership:
        raise ValueError("Seul le leader du groupe peut retirer un membre.")

    # The leader cannot remove themselves
    if user == requester:
        raise ValueError("Le leader ne peut pas se retirer lui-même.")

    # Mark the member as having left
    previous_status = member.status
    member.status = 'left'
    member.save(update_fields=['status'])

    _sync_capacity(group)
    record_group_activity(
        group, 'member_left', f'{user.get_username()} a quitté le groupe.',
        actor=requester, subject=user,
    )
    record_audit_event(
        requester, 'membership_removed', member,
        f'{requester.get_username()} a retiré {user.get_username()} du groupe.',
        previous_value={'status': previous_status, 'role': member.role},
        new_value={'status': member.status, 'role': member.role},
    )

    return member

@transaction.atomic
def change_member_role(group, target_user, requester, new_role):
    group = _locked_group(group)
    _assert_mutable(group)

    if new_role not in ['leader', 'member']:
        raise ValueError("Le rôle sélectionné est invalide.")

    # Check that the requester is the current leader
    current_leader = GroupMember.objects.filter(
        group=group,
        user=requester,
        status='active',
        role='leader'
    ).first()

    if not current_leader:
        raise ValueError("Seul le leader actuel peut modifier les rôles.")

    # Find the target member
    target_member = GroupMember.objects.filter(
        group=group,
        user=target_user,
        status='active'
    ).first()

    if not target_member:
        raise ValueError("Cette personne n’est pas membre actif du groupe.")

    # No change needed
    if target_member.role == new_role:
        raise ValueError("Cette personne possède déjà ce rôle.")

    # Transfer leadership
    if new_role == 'leader':
        previous_roles = {
            membership.pk: membership.role
            for membership in GroupMember.objects.filter(
                group=group, status='active', role='leader'
            )
        }
        GroupMember.objects.filter(
            group=group, status='active', role='leader'
        ).exclude(pk=target_member.pk).update(role='member')
        target_member.role = 'leader'
        target_member.save(update_fields=['role'])
        record_group_activity(
            group,
            'leadership_transferred',
            f'{requester.get_username()} a transféré le leadership à {target_user.get_username()}.',
            actor=requester,
            subject=target_user,
        )
        record_audit_event(
            requester, 'leadership_transferred', target_member,
            f'{requester.get_username()} a transféré le leadership à {target_user.get_username()}.',
            previous_value={
                'target_role': 'member',
                'leader_membership_ids': list(previous_roles),
            },
            new_value={
                'leader_membership_id': target_member.pk,
                'role': target_member.role,
            },
        )

    else:
        raise ValueError(
            "Le rôle de leader ne peut être transmis qu’à un autre membre actif."
        )

    return target_member
