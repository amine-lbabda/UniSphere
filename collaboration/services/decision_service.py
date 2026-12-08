
from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import Decision, GroupMember, ProjectActivity, ProjectMember, ProjectRole, Task
from collaboration.services.meeting_service import record_meeting_activity
from collaboration.services.task_assignment_service import assign_task
from collaboration.services.task_service import create_task
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def create_decision(
    meeting,
    requester,
    title,
    description="",
    responsible_member=None,
    deadline=None
):
    # Check that the requester is an active group member
    membership = GroupMember.objects.filter(
        group=meeting.related_group,
        user=requester,
        status='active'
    ).first()

    if not membership:
        raise ValueError("Only active group members can create decisions.")

    if not title or not title.strip():
        raise ValueError("Decision title cannot be empty.")

    # Check the responsible member, if provided
    if responsible_member is not None:
        if responsible_member.group_id != meeting.related_group.pk:
            raise ValueError(
                "The responsible member must belong to this project group."
            )

        if responsible_member.status != 'active':
            raise ValueError("The responsible member must be active.")

    if deadline is not None and deadline < meeting.date:
        raise ValueError("The deadline cannot be before the meeting date.")

    decision = Decision.objects.create(
        meeting=meeting,
        title=title.strip(),
        description=description,
        responsible_member=responsible_member,
        deadline=deadline,
        created_by=requester
    )
    record_meeting_activity(meeting, requester, 'decision_created', f'Décision créée : {decision.title}.')
    record_audit_event(
        requester, 'decision_created', decision,
        f'{requester.get_username()} a créé la décision {decision.title}.',
        new_value={'status': decision.status, 'deadline': decision.deadline.isoformat() if decision.deadline else None},
    )
    from collaboration.services.notification_service import create_notification
    for member in GroupMember.objects.filter(group=meeting.related_group, status='active').select_related('user'):
        if member.user_id == requester.pk:
            continue
        create_notification(member.user, 'decision', f'Décision à examiner : {decision.title}',
            f'{requester.get_username()} a ajouté un point à la réunion {meeting.title}.',
            related_object=decision, related_url=reverse('collaboration:meeting-detail', args=[meeting.pk]),
            event_key=f'decision-created:{decision.pk}:{member.pk}')
    return decision


@transaction.atomic
def update_decision_status(decision, requester, new_status):
    valid_statuses = ['pending', 'in_progress', 'completed']

    if new_status not in valid_statuses:
        raise ValueError("Invalid decision status.")

    is_leader = decision.meeting.related_group.members.filter(
        user=requester,
        role='leader',
        status='active'
    ).exists()

    is_responsible = (
        decision.responsible_member is not None
        and decision.responsible_member.user_id == requester.id
        and decision.responsible_member.status == 'active'
    )

    if not is_leader and not is_responsible:
        raise ValueError(
            "Only the group leader or responsible member can update this decision."
        )

    old_status = decision.status
    decision.status = new_status
    decision.save(update_fields=['status', 'updated_at'])
    if old_status != new_status:
        record_meeting_activity(decision.meeting, requester, 'decision_updated', f'Statut de la décision « {decision.title} » : {decision.get_status_display()}.')
        record_audit_event(
            requester, 'decision_status_changed', decision,
            f'{requester.get_username()} a modifié le statut de la décision {decision.title}.',
            previous_value={'status': old_status},
            new_value={'status': new_status},
        )

    return decision


@transaction.atomic
def update_decision(decision, requester, *, title, description="", responsible_member=None, deadline=None):
    membership = GroupMember.objects.filter(
        group=decision.meeting.related_group, user=requester, status='active'
    ).first()
    if not membership:
        raise ValueError("Only active group members can update this decision.")
    if membership.role != 'leader' and decision.created_by_id != requester.id:
        raise ValueError("Seul le responsable du groupe ou l’auteur peut modifier cette décision.")
    if not title or not title.strip():
        raise ValueError("Decision title cannot be empty.")
    if responsible_member is not None and (
        responsible_member.group_id != decision.meeting.related_group.pk
        or responsible_member.status != 'active'
    ):
        raise ValueError("The responsible member must be active in this project group.")
    if deadline is not None and deadline < decision.meeting.date:
        raise ValueError("The deadline cannot be before the meeting date.")
    previous_value = {
        'title': decision.title,
        'responsible_member_id': decision.responsible_member_id,
        'deadline': decision.deadline.isoformat() if decision.deadline else None,
    }
    decision.title = title.strip()
    decision.description = description
    decision.responsible_member = responsible_member
    decision.deadline = deadline
    decision.save()
    record_meeting_activity(decision.meeting, requester, 'decision_updated', f'Décision mise à jour : {decision.title}.')
    record_audit_event(
        requester, 'decision_modified', decision,
        f'{requester.get_username()} a modifié la décision {decision.title}.',
        previous_value=previous_value,
        new_value={
            'title': decision.title,
            'responsible_member_id': decision.responsible_member_id,
            'deadline': decision.deadline.isoformat() if decision.deadline else None,
        },
    )
    return decision


@transaction.atomic
def delete_decision(decision, requester):
    membership = GroupMember.objects.filter(
        group=decision.meeting.related_group, user=requester, status='active'
    ).first()
    if not membership:
        raise ValueError("Only active group members can delete this decision.")
    if membership.role != 'leader' and decision.created_by_id != requester.id:
        raise ValueError("Seul le responsable du groupe ou l’auteur peut supprimer cette décision.")
    title = decision.title
    record_meeting_activity(decision.meeting, requester, 'decision_deleted', f'Décision supprimée : {title}.')
    record_audit_event(
        requester, 'decision_deleted', decision,
        f'{requester.get_username()} a supprimé la décision {title}.',
        previous_value={'title': title, 'status': decision.status},
    )
    decision.delete()


@transaction.atomic
def convert_decision_to_task(decision, requester):
    decision = Decision.objects.select_for_update().select_related(
        'meeting__project__group', 'meeting__group', 'responsible_member__user'
    ).get(pk=decision.pk)
    group = decision.meeting.related_group
    if not GroupMember.objects.filter(group=group, user=requester, role='leader', status='active').exists():
        raise ValueError('Seul le leader du groupe peut convertir une action en tâche.')
    if decision.converted_task_id:
        return decision.converted_task
    project = decision.meeting.project
    if not project:
        raise ValueError('Cette réunion de groupe n’est pas liée à un projet; elle ne peut pas créer une tâche.')
    if not decision.responsible_member or decision.responsible_member.status != 'active':
        raise ValueError('Choisissez un membre actif responsable avant de convertir cette action.')
    if not decision.deadline:
        raise ValueError('Ajoutez une échéance avant de convertir cette action.')
    if decision.deadline < project.start_date or decision.deadline > project.deadline:
        raise ValueError('L’échéance doit se trouver dans la période du projet.')
    if decision.status == 'completed':
        raise ValueError('Une action terminée n’a pas besoin d’être convertie.')
    start_date = max(project.start_date, min(timezone.localdate(), decision.deadline))
    task = create_task(project, requester, decision.title, decision.description, start_date,
        decision.deadline, priority='medium')
    task.source_meeting = decision.meeting
    task.save(update_fields=['source_meeting', 'updated_at'])
    role, _ = ProjectRole.objects.get_or_create(project=project, name='Action item', defaults={'description': 'Responsable d’une action de réunion'})
    project_member, _ = ProjectMember.objects.get_or_create(project=project,
        group_member=decision.responsible_member, defaults={'role': role})
    assign_task(task, project_member, requester)
    decision.converted_task = task
    if decision.status == 'pending':
        decision.status = 'in_progress'
    decision.save(update_fields=['converted_task', 'status', 'updated_at'])
    record_meeting_activity(decision.meeting, requester, 'meeting_action_item_converted',
        f'Action « {decision.title} » convertie en tâche.')
    record_audit_event(
        requester, 'decision_converted_to_task', decision,
        f'{requester.get_username()} a converti la décision {decision.title} en tâche.',
        new_value={'task_id': task.pk},
    )
    return task


def get_meeting_decisions(meeting):
    return Decision.objects.filter(
        meeting=meeting
    ).select_related(
        'responsible_member__user',
        'created_by'
    ).order_by('-created_at')
