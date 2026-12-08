from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import GroupActivity, GroupMember, Meeting, MeetingAttendance, ProjectActivity
from collaboration.services.audit_service import record_audit_event


def record_meeting_activity(meeting, requester, event, description):
    if meeting.project_id:
        return ProjectActivity.objects.create(project=meeting.project, actor=requester, event=event, description=description)
    return GroupActivity.objects.create(group=meeting.group, actor=requester, event_type=event, description=description)


def _is_active_member(group, user):
    return GroupMember.objects.filter(group=group, user=user, status='active').exists()


def _is_group_leader(group, user):
    return GroupMember.objects.filter(
        group=group, user=user, role='leader', status='active'
    ).exists()


@transaction.atomic
def create_meeting(project, requester, title, description, date, start_time, end_time,
                   location='', meeting_link='', agenda='', group=None):
    if (project is None) == (group is None):
        raise ValueError('Associez la réunion à un seul groupe ou projet.')
    scope_group = project.group if project else group
    if scope_group.archived_at or scope_group.status == 'archived' or (project and project.archived_at):
        raise ValueError('Cet espace est archivé.')
    if not GroupMember.objects.filter(group=scope_group, user=requester, status='active').exists():
        raise ValueError('Seuls les membres actifs peuvent organiser des réunions.')
    if not title or not title.strip():
        raise ValueError('Le nom de la réunion ne peut pas être vide.')
    if end_time <= start_time:
        raise ValueError("L'heure de fin doit être postérieure à l'heure de début.")
    if date < timezone.localdate():
        raise ValueError('La date de la réunion ne peut pas être passée.')
    if project and not (project.start_date <= date <= project.deadline):
        raise ValueError('La date doit se trouver dans la période du projet.')
    meeting = Meeting.objects.create(project=project, group=group, title=title.strip(), description=description,
        agenda=agenda, date=date, start_time=start_time, end_time=end_time, location=location,
        meeting_link=meeting_link, organizer=requester)
    record_meeting_activity(meeting, requester, 'meeting_created', f'Réunion planifiée : {meeting.title}.')
    record_audit_event(
        requester, 'meeting_created', meeting,
        f'{requester.get_username()} a planifié la réunion {meeting.title}.',
        new_value={
            'date': meeting.date.isoformat(),
            'start_time': meeting.start_time.isoformat(),
            'end_time': meeting.end_time.isoformat(),
            'status': meeting.status,
        },
    )
    return meeting


@transaction.atomic
def update_meeting(meeting, requester, *, title, description, date, start_time, end_time,
                   location='', meeting_link='', status=None, agenda=None, project=None, group=None):
    current_group = meeting.related_group
    current_project = meeting.project
    if current_group.archived_at or current_group.status == 'archived' or (meeting.project_id and meeting.project.archived_at):
        raise ValueError('Un espace archivé ne peut pas être modifié.')
    previous_value = {
        'date': meeting.date.isoformat(),
        'start_time': meeting.start_time.isoformat(),
        'end_time': meeting.end_time.isoformat(),
        'status': meeting.status,
        'group_id': meeting.related_group.pk,
        'project_id': meeting.project_id,
    }
    if not _is_active_member(current_group, requester):
        raise ValueError('Vous devez être membre actif de cet espace pour modifier cette réunion.')
    is_scope_change = (
        (project is not None or group is not None)
        and (project != meeting.project or group != meeting.group)
    )
    is_leader = _is_group_leader(current_group, requester)
    if meeting.organizer_id != requester.id and not is_leader:
        raise ValueError("Seul l'organisateur ou le leader peut modifier cette réunion.")
    if is_scope_change and not is_leader:
        raise ValueError('Seul le leader peut déplacer une réunion vers un autre espace.')
    if not title or not title.strip():
        raise ValueError('Le nom de la réunion ne peut pas être vide.')
    if end_time <= start_time:
        raise ValueError("L'heure de fin doit être postérieure à l'heure de début.")
    if status is not None and status not in dict(Meeting.STATUS_CHOICES):
        raise ValueError('Le statut de la réunion est invalide.')
    if project is not None or group is not None:
        if (project is None) == (group is None):
            raise ValueError('Associez la réunion à un seul groupe ou projet.')
        new_group = project.group if project else group
        if not _is_active_member(new_group, requester):
            raise ValueError('Vous devez être membre actif du nouvel espace.')
        if is_scope_change and not _is_group_leader(new_group, requester):
            raise ValueError('Vous devez être leader du nouvel espace pour y déplacer cette réunion.')
        meeting.project, meeting.group = project, group
    scope_group = meeting.related_group
    if scope_group.archived_at or (meeting.project_id and meeting.project.archived_at):
        raise ValueError('Un espace archivé ne peut pas recevoir cette réunion.')
    if meeting.project_id and not (meeting.project.start_date <= date <= meeting.project.deadline):
        raise ValueError('La date doit se trouver dans la période du projet.')
    meeting.title, meeting.description = title.strip(), description
    if agenda is not None:
        meeting.agenda = agenda
    meeting.date, meeting.start_time, meeting.end_time = date, start_time, end_time
    meeting.location, meeting.meeting_link = location, meeting_link
    if status is not None:
        meeting.status = status
    meeting.save()
    event = 'meeting_cancelled' if status == 'cancelled' else 'meeting_updated'
    record_meeting_activity(meeting, requester, event, f"{'Réunion annulée' if status == 'cancelled' else 'Réunion mise à jour'} : {meeting.title}.")
    if is_scope_change:
        if current_project:
            ProjectActivity.objects.create(
                project=current_project, actor=requester, event='meeting_updated',
                description=f'Réunion déplacée vers un autre espace : {meeting.title}.',
            )
        else:
            GroupActivity.objects.create(
                group=current_group, actor=requester, event_type='meeting_updated',
                description=f'Réunion déplacée vers un autre espace : {meeting.title}.',
            )
        record_audit_event(
            requester, 'meeting_scope_changed', meeting,
            f'{requester.get_username()} a déplacé une réunion hors de cet espace.',
            previous_value=previous_value,
            new_value={
                'group_id': meeting.related_group.pk,
                'project_id': meeting.project_id,
            },
            group=current_group,
            project=current_project,
        )
    record_audit_event(
        requester, event, meeting,
        f'{requester.get_username()} a modifié la réunion {meeting.title}.',
        previous_value=previous_value,
        new_value={
            'date': meeting.date.isoformat(),
            'start_time': meeting.start_time.isoformat(),
            'end_time': meeting.end_time.isoformat(),
            'status': meeting.status,
            'group_id': meeting.related_group.pk,
            'project_id': meeting.project_id,
        },
    )
    return meeting


@transaction.atomic
def invite_meeting_participant(meeting, requester, group_member):
    group = meeting.related_group
    if not _is_active_member(group, requester):
        raise ValueError('Vous devez être membre actif de cet espace pour inviter des participants.')
    authorized = meeting.organizer_id == requester.id or _is_group_leader(group, requester)
    if not authorized:
        raise ValueError('Seul l’organisateur ou le leader peut inviter des participants.')
    if meeting.status != 'scheduled' or group.archived_at or group.status == 'archived':
        raise ValueError('Cette réunion ne peut plus recevoir de participants.')
    if group_member.group_id != group.pk or group_member.status != 'active':
        raise ValueError('Le participant doit être un membre actif de cet espace.')
    attendance, created = MeetingAttendance.objects.get_or_create(meeting=meeting, group_member=group_member)
    if not created:
        raise ValueError('Ce participant a déjà été invité.')
    record_meeting_activity(meeting, requester, 'meeting_participant_invited', f'{group_member.user.get_username()} invité à « {meeting.title} ».')
    from collaboration.services.notification_service import create_notification
    create_notification(group_member.user, 'meeting', f'Invitation : {meeting.title}',
        f'{meeting.date:%d/%m/%Y} à {meeting.start_time:%H:%M}.', related_object=meeting,
        related_url=reverse('collaboration:meeting-detail', args=[meeting.pk]),
        event_key=f'meeting-invitation:{meeting.pk}:{group_member.pk}')
    return attendance
