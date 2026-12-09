
from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import (
    MeetingAttendance,
    GroupMember
)
from collaboration.services.meeting_service import record_meeting_activity
from collaboration.services.audit_service import record_audit_event


@transaction.atomic
def initialize_meeting_attendance(meeting, requester):

    # Only the organizer can initialize attendance
    if meeting.organizer_id != requester.id:
        raise ValueError("Only the meeting organizer can initialize attendance.")

    # Get all active members of the project's group
    active_members = GroupMember.objects.filter(
        group=meeting.related_group,
        status='active'
    )

    # Create one pending attendance record per member
    for member in active_members:
        attendance, created = MeetingAttendance.objects.get_or_create(
            meeting=meeting,
            group_member=member
        )
        if created and member.user_id != requester.id:
            from collaboration.services.notification_service import create_notification
            create_notification(member.user, 'meeting', f'Invitation : {meeting.title}',
                f'{meeting.date:%d/%m/%Y} à {meeting.start_time:%H:%M}.', related_object=meeting,
                related_url=reverse('collaboration:meeting-detail', args=[meeting.pk]),
                event_key=f'meeting-invitation:{meeting.pk}:{member.pk}')

    return MeetingAttendance.objects.filter(meeting=meeting)


@transaction.atomic
def respond_to_meeting(meeting, requester, response):

    if response not in ['accepted', 'declined']:
        raise ValueError("Response must be accepted or declined.")

    # Find the requester's active group membership
    membership = GroupMember.objects.filter(
        group=meeting.related_group,
        user=requester,
        status='active'
    ).first()

    if not membership:
        raise ValueError("You are not an active member of this group.")

    if meeting.status != 'scheduled':
        raise ValueError("You can only respond to scheduled meetings.")

    attendance = MeetingAttendance.objects.filter(
        meeting=meeting,
        group_member=membership
    ).first()

    if not attendance:
        raise ValueError("No attendance record exists for this meeting.")

    old_status = attendance.status
    attendance.status = response
    attendance.responded_at = timezone.now()
    attendance.save(update_fields=['status', 'responded_at'])
    record_meeting_activity(meeting, requester, 'meeting_updated',
        f'{requester.get_username()} a répondu : {attendance.get_status_display()} pour « {meeting.title} ».')
    record_audit_event(
        requester, 'meeting_attendance_changed', attendance,
        f'{requester.get_username()} a répondu pour la réunion {meeting.title}.',
        previous_value={'status': old_status},
        new_value={'status': response},
    )

    return attendance


def get_meeting_attendance(meeting):

    return MeetingAttendance.objects.filter(
        meeting=meeting
    ).select_related(
        'group_member__user'
    )


@transaction.atomic
def record_meeting_presence(meeting, requester, presences):
    """Présence réelle notée après le début de la réunion. presences = {attendance_id: 'present'|'late'|'absent'|''}."""
    is_leader = GroupMember.objects.filter(
        group=meeting.related_group, user=requester, role='leader', status='active'
    ).exists()
    if meeting.organizer_id != requester.id and not is_leader:
        raise ValueError("Seul l’organisateur ou le responsable du groupe peut noter les présences.")
    if meeting.status == 'cancelled':
        raise ValueError("Une réunion annulée n’a pas de présences.")
    if meeting.date > timezone.localdate():
        raise ValueError("Les présences se notent le jour de la réunion ou après.")
    allowed = {value for value, _ in MeetingAttendance.PRESENCE_CHOICES} | {''}
    now = timezone.now()
    changed = 0
    for attendance in MeetingAttendance.objects.filter(meeting=meeting, pk__in=list(presences)):
        value = presences.get(attendance.pk, '')
        if value not in allowed:
            raise ValueError("Valeur de présence invalide.")
        if attendance.presence != value:
            attendance.presence = value
            attendance.presence_recorded_at = now if value else None
            attendance.save(update_fields=['presence', 'presence_recorded_at'])
            changed += 1
    if changed:
        record_meeting_activity(meeting, requester, 'meeting_updated',
            f'{requester.get_username()} a noté les présences de « {meeting.title} ».')
    return changed
