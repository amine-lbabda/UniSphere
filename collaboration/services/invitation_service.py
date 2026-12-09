from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import GroupInvitation, GroupMember
from collaboration.services.group_activity_service import record_group_activity
from collaboration.services.audit_service import record_audit_event
from collaboration.services.group_membership_service import _activate_membership, _locked_group


@transaction.atomic
def send_invitation(group, invited_user, requester, expires_in_days=14):
    group = _locked_group(group)
    if not GroupMember.objects.filter(group=group, user=requester, role='leader', status='active').exists():
        raise ValueError('Seul le leader actif peut envoyer des invitations.')
    if group.status in ('closed', 'archived') or group.archived_at:
        raise ValueError('Ce groupe n’accepte pas de nouvelles invitations.')
    if GroupMember.objects.filter(group=group, status='active').count() >= group.max_members:
        group.status = 'full'
        group.save(update_fields=['status'])
        raise ValueError('Ce groupe est complet.')
    if GroupMember.objects.filter(group=group, user=invited_user, status='active').exists():
        raise ValueError('Cette personne est déjà membre du groupe.')
    from collaboration.levels import ensure_same_level
    ensure_same_level(group, invited_user, who=invited_user.get_full_name() or invited_user.get_username())
    if hasattr(invited_user, 'is_active') and not invited_user.is_active:
        raise ValueError('Ce compte utilisateur est désactivé.')
    if expires_in_days < 1:
        raise ValueError('La durée de validité doit être positive.')
    if GroupInvitation.objects.filter(group=group, invited_user=invited_user, status='pending').exists():
        raise ValueError('Une invitation est déjà en attente pour cette personne.')
    try:
        invitation = GroupInvitation.objects.create(
            group=group,
            invited_user=invited_user,
            invited_by=requester,
            expires_at=timezone.now() + timedelta(days=expires_in_days),
        )
    except IntegrityError as exc:
        raise ValueError('Une invitation est déjà en attente pour cette personne.') from exc
    record_group_activity(
        group, 'invitation_sent', f'{requester.get_username()} a invité {invited_user.get_username()}.',
        actor=requester, subject=invited_user,
    )
    record_audit_event(
        requester, 'invitation_sent', invitation,
        f'{requester.get_username()} a invité {invited_user.get_username()} au groupe {group.name}.',
        new_value={'status': invitation.status},
    )
    from collaboration.services.notification_service import create_notification
    create_notification(invited_user, 'group', f'Invitation au groupe {group.name}',
        f'{requester.get_username()} vous invite à rejoindre ce groupe.', related_object=invitation,
        related_url=reverse('collaboration:invitation-list'), event_key=f'group-invitation:{invitation.pk}')
    return invitation


@transaction.atomic
def respond_to_invitation(invitation, requester, response):
    if invitation.invited_user_id != requester.id:
        raise ValueError('Vous ne pouvez pas répondre à l’invitation d’une autre personne.')
    if response not in ('accepted', 'rejected'):
        raise ValueError('La réponse à l’invitation est invalide.')
    group = _locked_group(invitation.group)
    invitation = GroupInvitation.objects.select_for_update().get(pk=invitation.pk)
    if invitation.status != 'pending':
        raise ValueError('Cette invitation a déjà été traitée.')
    now = timezone.now()
    if invitation.expires_at and invitation.expires_at <= now:
        invitation.status = 'expired'
        invitation.responded_at = now
        invitation.save(update_fields=['status', 'responded_at'])
        record_group_activity(
            group, 'invitation_expired', f'L’invitation de {requester.get_username()} a expiré.',
            actor=requester, subject=requester,
        )
        record_audit_event(
            requester, 'invitation_expired', invitation,
            f'L’invitation de {requester.get_username()} au groupe {group.name} a expiré.',
            previous_value={'status': 'pending'},
            new_value={'status': invitation.status},
        )
        return invitation
    if response == 'accepted':
        _activate_membership(group, requester, actor=requester)
    invitation.status = response
    invitation.responded_at = now
    invitation.save(update_fields=['status', 'responded_at'])
    event_type = 'invitation_accepted' if response == 'accepted' else 'invitation_rejected'
    description = (
        f'{requester.get_username()} a accepté l’invitation.'
        if response == 'accepted'
        else f'{requester.get_username()} a refusé l’invitation.'
    )
    record_group_activity(group, event_type, description, actor=requester, subject=requester)
    record_audit_event(
        requester, f'invitation_{response}', invitation,
        description,
        previous_value={'status': 'pending'},
        new_value={'status': invitation.status},
    )
    return invitation


def get_user_invitations(user):
    return GroupInvitation.objects.filter(invited_user=user).select_related(
        'group', 'invited_by'
    ).order_by('-created_at')


def get_group_invitations(group):
    return GroupInvitation.objects.filter(group=group).select_related(
        'invited_user', 'invited_by'
    ).order_by('-created_at')
