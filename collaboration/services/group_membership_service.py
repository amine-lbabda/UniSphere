from django.db import IntegrityError, transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import Group, GroupActivity, GroupJoinRequest, GroupMember
from collaboration.services.group_activity_service import record_group_activity
from collaboration.services.audit_service import record_audit_event


def _locked_group(group):
    return Group.objects.select_for_update().get(pk=group.pk)


def _active_member_count(group):
    return GroupMember.objects.filter(group=group, status='active').count()


def _ensure_joinable(group):
    if group.status in ('closed', 'archived') or group.archived_at:
        raise ValueError('Ce groupe ne peut pas accueillir de nouveaux membres.')
    if _active_member_count(group) >= group.max_members:
        if group.status != 'full':
            group.status = 'full'
            group.save(update_fields=['status'])
        raise ValueError('Ce groupe a atteint sa capacité maximale.')


def _sync_capacity_status(group):
    if group.status in ('closed', 'archived') or group.archived_at:
        return
    expected = 'full' if _active_member_count(group) >= group.max_members else 'open'
    if group.status != expected:
        group.status = expected
        group.save(update_fields=['status'])


def _activate_membership(group, user, actor=None):
    _ensure_joinable(group)
    membership = GroupMember.objects.filter(group=group, user=user).first()
    if membership and membership.status == 'active':
        raise ValueError('Vous êtes déjà membre de ce groupe.')
    previous_value = (
        {'status': membership.status, 'role': membership.role}
        if membership else {}
    )
    if membership:
        membership.status = 'active'
        membership.role = 'member'
        membership.save(update_fields=['status', 'role'])
    else:
        membership = GroupMember.objects.create(
            group=group, user=user, role='member', status='active'
        )
    _sync_capacity_status(group)
    record_group_activity(
        group, 'member_joined', f'{user.get_username()} a rejoint le groupe.',
        actor=actor, subject=user,
    )
    record_audit_event(
        actor or user, 'membership_added', membership,
        f'{user.get_username()} a rejoint le groupe {group.name}.',
        previous_value=previous_value,
        new_value={'status': membership.status, 'role': membership.role},
    )
    return membership


@transaction.atomic
def request_group_membership(group, user, message=''):
    from collaboration.levels import ensure_same_level

    group = _locked_group(group)
    _ensure_joinable(group)
    if GroupMember.objects.filter(group=group, user=user, status='active').exists():
        raise ValueError('Vous êtes déjà membre de ce groupe.')
    ensure_same_level(group, user)
    if GroupJoinRequest.objects.filter(group=group, user=user, status='pending').exists():
        raise ValueError('Une demande est déjà en attente pour ce groupe.')
    try:
        request = GroupJoinRequest.objects.create(
            group=group, user=user, message=(message or '').strip(),
        )
    except IntegrityError as exc:
        raise ValueError('Une demande est déjà en attente pour ce groupe.') from exc
    record_group_activity(
        group, 'join_requested', f'{user.get_username()} a demandé à rejoindre le groupe.',
        actor=user, subject=user,
    )
    from collaboration.services.notification_service import create_notification
    for leader_id in GroupMember.objects.filter(group=group, role='leader', status='active').values_list('user_id', flat=True):
        create_notification(GroupMember.objects.get(group=group, user_id=leader_id).user, 'group',
            f'Demande pour {group.name}', f'{user.get_username()} demande à rejoindre le groupe.',
            related_object=request, related_url=reverse('collaboration:group-review-requests'),
            event_key=f'join-request:{request.pk}:leader:{leader_id}')
    return request


@transaction.atomic
def review_join_request(join_request, reviewer, decision):
    group = _locked_group(join_request.group)
    join_request = GroupJoinRequest.objects.select_for_update().get(pk=join_request.pk)
    if decision not in ('accepted', 'rejected'):
        raise ValueError('La réponse à la demande est invalide.')
    if join_request.status != 'pending':
        raise ValueError('Cette demande a déjà été traitée.')
    if not GroupMember.objects.filter(
        group=group, user=reviewer, role='leader', status='active'
    ).exists():
        raise ValueError('Seul le leader actif peut traiter les demandes.')

    if decision == 'accepted':
        _activate_membership(group, join_request.user, actor=reviewer)
    join_request.status = decision
    join_request.responded_at = timezone.now()
    join_request.reviewed_by = reviewer
    join_request.save(update_fields=['status', 'responded_at', 'reviewed_by'])
    event = 'join_request_accepted' if decision == 'accepted' else 'join_request_rejected'
    description = (
        f'La demande de {join_request.user.get_username()} a été '
        f'{"acceptée" if decision == "accepted" else "refusée"}.'
    )
    record_group_activity(group, event, description, actor=reviewer, subject=join_request.user)
    from collaboration.services.notification_service import create_notification
    create_notification(join_request.user, 'group', f'Demande {"acceptée" if decision == "accepted" else "refusée"}',
        f'Votre demande pour {group.name} a été {"acceptée" if decision == "accepted" else "refusée"}.',
        related_object=group, related_url=reverse('collaboration:group-detail', args=[group.pk]),
        event_key=f'join-request-result:{join_request.pk}')
    return join_request


@transaction.atomic
def archive_group(group, requester):
    group = _locked_group(group)
    if not GroupMember.objects.filter(
        group=group, user=requester, role='leader', status='active'
    ).exists():
        raise ValueError('Seul le leader actif peut archiver le groupe.')
    if group.status == 'archived':
        raise ValueError('Ce groupe est déjà archivé.')
    previous_status = group.status
    group.status = 'archived'
    group.archived_at = timezone.now()
    group.archived_by = requester
    group.save(update_fields=['status', 'archived_at', 'archived_by'])
    record_group_activity(
        group, 'group_archived', f'{requester.get_username()} a archivé le groupe.',
        actor=requester,
    )
    record_audit_event(
        requester, 'group_archived', group,
        f'{requester.get_username()} a archivé le groupe {group.name}.',
        previous_value={'status': previous_status},
        new_value={'status': group.status},
    )
    return group


@transaction.atomic
def restore_group(group, requester):
    group = _locked_group(group)
    if not GroupMember.objects.filter(
        group=group, user=requester, role='leader', status='active'
    ).exists():
        raise ValueError('Seul le leader actif peut restaurer le groupe.')
    if group.status != 'archived':
        raise ValueError('Ce groupe n’est pas archivé.')
    group.archived_at = None
    group.archived_by = None
    group.status = 'open'
    group.save(update_fields=['status', 'archived_at', 'archived_by'])
    _sync_capacity_status(group)
    record_group_activity(
        group, 'group_restored', f'{requester.get_username()} a restauré le groupe.',
        actor=requester,
    )
    record_audit_event(
        requester, 'group_restored', group,
        f'{requester.get_username()} a restauré le groupe {group.name}.',
        previous_value={'status': 'archived'},
        new_value={'status': group.status},
    )
    return group
