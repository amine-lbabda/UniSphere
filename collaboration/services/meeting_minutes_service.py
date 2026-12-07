
from django.db import transaction

from collaboration.models import MeetingMinutes, GroupMember
from collaboration.services.meeting_service import record_meeting_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def create_meeting_minutes(
    meeting,
    requester,
    discussion_summary,
    decisions="",
    action_items=""
):

    # Only active group members can record minutes
    membership = GroupMember.objects.filter(
        group=meeting.related_group,
        user=requester,
        status='active'
    ).first()

    if not membership:
        raise ValueError("Only active group members can record minutes.")

    if not discussion_summary or not discussion_summary.strip():
        raise ValueError("Discussion summary cannot be empty.")

    # One set of minutes per meeting
    if MeetingMinutes.objects.filter(meeting=meeting).exists():
        raise ValueError("Meeting minutes already exist.")

    minutes = MeetingMinutes.objects.create(
        meeting=meeting,
        discussion_summary=discussion_summary.strip(),
        decisions=decisions,
        action_items=action_items,
        created_by=requester
    )
    record_meeting_activity(meeting, requester, 'meeting_updated', f'Compte rendu ajouté : {meeting.title}.')
    record_audit_event(
        requester, 'minutes_created', minutes,
        f'{requester.get_username()} a ajouté un compte rendu à {meeting.title}.',
        new_value={'discussion_summary_present': bool(minutes.discussion_summary)},
    )
    return minutes


@transaction.atomic
def update_meeting_minutes(
    minutes,
    requester,
    discussion_summary,
    decisions="",
    action_items=""
):

    group = minutes.meeting.related_group
    membership = GroupMember.objects.filter(
        group=group, user=requester, status='active'
    ).first()
    if not membership:
        raise ValueError("Only active group members can update these minutes.")

    is_creator = minutes.created_by_id == requester.id

    is_leader = membership.role == 'leader'

    if not is_creator and not is_leader:
        raise ValueError("You are not allowed to update these minutes.")

    if not discussion_summary or not discussion_summary.strip():
        raise ValueError("Discussion summary cannot be empty.")

    previous_value = {
        'discussion_summary_present': bool(minutes.discussion_summary),
        'decisions_present': bool(minutes.decisions),
        'action_items_present': bool(minutes.action_items),
    }
    minutes.discussion_summary = discussion_summary.strip()
    minutes.decisions = decisions
    minutes.action_items = action_items

    minutes.save()
    record_meeting_activity(minutes.meeting, requester, 'meeting_updated', f'Compte rendu modifié : {minutes.meeting.title}.')
    record_audit_event(
        requester, 'minutes_modified', minutes,
        f'{requester.get_username()} a modifié le compte rendu de {minutes.meeting.title}.',
        previous_value=previous_value,
        new_value={
            'discussion_summary_present': bool(minutes.discussion_summary),
            'decisions_present': bool(minutes.decisions),
            'action_items_present': bool(minutes.action_items),
        },
    )

    return minutes


@transaction.atomic
def delete_meeting_minutes(minutes, requester):
    group = minutes.meeting.related_group
    membership = GroupMember.objects.filter(
        group=group, user=requester, status='active'
    ).first()
    if not membership:
        raise ValueError("Only active group members can delete these minutes.")
    if minutes.created_by_id != requester.id and membership.role != 'leader':
        raise ValueError("You are not allowed to delete these minutes.")

    meeting = minutes.meeting
    record_meeting_activity(
        meeting, requester, 'meeting_updated',
        f'Compte rendu supprimé : {meeting.title}.',
    )
    record_audit_event(
        requester, 'minutes_deleted', minutes,
        f'{requester.get_username()} a supprimé le compte rendu de {meeting.title}.',
        previous_value={'deleted': False},
        new_value={'deleted': True},
    )
    minutes.delete()
