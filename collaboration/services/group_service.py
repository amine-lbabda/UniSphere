
from django.db import transaction
from collaboration.models import Group, GroupMember
from collaboration.services.group_activity_service import record_group_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def create_group(name, description, creator, max_members=5):
    if not name or not name.strip():
        raise ValueError("Le nom du groupe ne peut pas être vide.")
    if max_members < 1:
        raise ValueError("Le nombre maximal de membres doit être au moins égal à 1.")

    from collaboration.levels import student_level

    group = Group.objects.create(
        academic_level=student_level(creator),
        name=name,
        description=description,
        created_by=creator,
        max_members=max_members,
        status='full' if max_members == 1 else 'open',
    )

    GroupMember.objects.create(
        group=group,
        user=creator,
        role='leader',
        status='active'
    )
    record_group_activity(
        group, 'group_created', f'{creator.get_username()} a créé le groupe.',
        actor=creator, subject=creator,
    )
    record_group_activity(
        group, 'member_joined', f'{creator.get_username()} a rejoint le groupe comme leader.',
        actor=creator, subject=creator,
    )
    record_audit_event(
        creator, 'group_created', group,
        f'{creator.get_username()} a créé un groupe.',
        new_value={'name': group.name, 'max_members': group.max_members},
    )
    return group
