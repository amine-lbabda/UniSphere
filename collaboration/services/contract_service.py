

from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import (
    TeamContract,
    ContractAcceptance,
    GroupMember
)
from collaboration.services.audit_service import record_audit_event


def _notify_pending_acceptances(contract):
    from collaboration.services.notification_service import create_notification
    for acceptance in contract.acceptances.filter(accepted=False).select_related('member__user'):
        create_notification(acceptance.member.user, 'contract', f'Contrat à accepter : {contract.group.name}',
            'Une nouvelle version de la charte d’équipe attend votre acceptation.',
            related_object=contract, related_url=reverse('collaboration:group-contract', args=[contract.group_id]),
            event_key=f'contract-acceptance:{acceptance.pk}:{contract.updated_at.isoformat()}')


@transaction.atomic
def create_contract(group, requester, rules, objectives):

    # Only the group leader can create the contract
    leader = GroupMember.objects.filter(
        group=group,
        user=requester,
        role='leader',
        status='active'
    ).first()

    if not leader:
        raise ValueError("Only the group leader can create a contract.")

    # Check if a contract already exists
    if TeamContract.objects.filter(group=group).exists():
        raise ValueError("This group already has a contract.")

    # Create the contract
    contract = TeamContract.objects.create(
        group=group,
        rules=rules,
        objectives=objectives
    )

    # Create an acceptance record for every active member
    active_members = GroupMember.objects.filter(
        group=group,
        status='active'
    )

    for member in active_members:
        ContractAcceptance.objects.create(
            contract=contract,
            member=member
        )

    _notify_pending_acceptances(contract)
    record_audit_event(
        requester, 'contract_created', contract,
        f'Contrat créé pour le groupe {group.name}.',
        new_value={'created': True},
    )

    return contract


@transaction.atomic
def accept_contract(contract, user):

    # Find the user's active membership
    member = GroupMember.objects.filter(
        group=contract.group,
        user=user,
        status='active'
    ).first()

    if not member:
        raise ValueError("You are not an active member of this group.")

    # Find the acceptance record
    acceptance = ContractAcceptance.objects.filter(
        contract=contract,
        member=member
    ).first()

    if not acceptance:
        acceptance = ContractAcceptance.objects.create(contract=contract, member=member)

    if acceptance.accepted:
        raise ValueError("You have already accepted this contract.")

    acceptance.accepted = True
    acceptance.accepted_at = timezone.now()
    acceptance.save()
    record_audit_event(
        user, 'contract_accepted', acceptance,
        f'{user.get_username()} a accepté le contrat du groupe {contract.group.name}.',
        previous_value={'accepted': False},
        new_value={'accepted': True},
        group=contract.group,
    )

    return acceptance

@transaction.atomic
def update_contract(contract, requester, rules, objectives):

    # Only the current group leader can update the contract
    leader = GroupMember.objects.filter(
        group=contract.group,
        user=requester,
        role='leader',
        status='active'
    ).first()

    if not leader:
        raise ValueError("Only the group leader can update the contract.")

    previous_value = {
        'rules_changed': contract.rules != rules,
        'objectives_changed': contract.objectives != objectives,
    }
    contract.rules = rules
    contract.objectives = objectives
    contract.save()

    # Get all active members
    active_members = GroupMember.objects.filter(
        group=contract.group,
        status='active'
    )

    # Reset acceptance for every active member
    for member in active_members:
        acceptance, created = ContractAcceptance.objects.get_or_create(
            contract=contract,
            member=member
        )

        acceptance.accepted = False
        acceptance.accepted_at = None
        acceptance.save()

    ContractAcceptance.objects.filter(contract=contract).exclude(
        member__in=active_members
    ).delete()

    _notify_pending_acceptances(contract)
    record_audit_event(
        requester, 'contract_modified', contract,
        f'{requester.get_username()} a modifié le contrat du groupe {contract.group.name}.',
        previous_value=previous_value,
        new_value=previous_value.copy(),
    )

    return contract

def is_contract_fully_accepted(contract):

    active_members = GroupMember.objects.filter(
        group=contract.group,
        status='active'
    )

    for member in active_members:
        acceptance = ContractAcceptance.objects.filter(
            contract=contract,
            member=member,
            accepted=True
        ).exists()

        if not acceptance:
            return False

    return True


@transaction.atomic
def delete_contract(contract, requester):
    is_leader = GroupMember.objects.filter(
        group=contract.group, user=requester, role='leader', status='active'
    ).exists()
    if not is_leader:
        raise ValueError("Only the group leader can delete the team contract.")
    record_audit_event(
        requester, 'contract_deleted', contract,
        f'{requester.get_username()} a supprimé le contrat du groupe {contract.group.name}.',
        previous_value={'deleted': True},
    )
    contract.delete()
