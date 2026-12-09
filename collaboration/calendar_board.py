"""Données du calendrier d'équipe (vue Mois / Semaine / Jour).

Tout est calculé à partir des vraies données : groupes, projets, tâches,
jalons et réunions de l'utilisateur. Aucune valeur inventée.
"""
import calendar as calendar_module
from datetime import datetime, time, timedelta

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from .models import GroupMember, Meeting, Project, ProjectMilestone, Task
from .services.project_progress_service import calculate_project_progress

HOUR_PX = 88            # hauteur d'une heure dans la grille Semaine / Jour
PALETTE = 6             # nombre de couleurs d'équipe (classes .tone-0 … .tone-5)
VIEWS = ('month', 'week', 'day')


def person(user):
    """Avatar d'un membre : photo choisie à l'inscription, sinon initiales."""
    if user is None:
        return None
    profile = getattr(user, 'profile', None)
    name = user.get_full_name() or user.get_username()
    initials = ''.join(part[0] for part in name.split()[:2]).upper() or '?'
    photo = ''
    if profile is not None:
        try:
            photo = profile.photo_url or ''
        except (AttributeError, ValueError):
            photo = ''
    return {'name': name, 'initials': initials, 'photo': photo}


def tone_for(group_id):
    return (group_id or 0) % PALETTE


def period_for(view_mode, anchor):
    if view_mode == 'day':
        return anchor, anchor + timedelta(days=1), [anchor], anchor - timedelta(days=1), anchor + timedelta(days=1)
    if view_mode == 'week':
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=7), [start + timedelta(days=i) for i in range(7)], \
            start - timedelta(days=7), start + timedelta(days=7)
    start = anchor.replace(day=1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    days = [d for week in calendar_module.Calendar(firstweekday=0).monthdatescalendar(anchor.year, anchor.month) for d in week]
    return start, end, days, (start - timedelta(days=1)).replace(day=1), end


def _minutes(value):
    return value.hour * 60 + value.minute


def team_cards(groups):
    """Cartes colorées des équipes : membres, projet, avancement réel."""
    cards = []
    for group in groups.prefetch_related('members__user__profile'):
        members = [m for m in group.members.all() if m.status == 'active']
        project = Project.objects.filter(group=group, archived_at__isnull=True).first()
        cards.append({
            'group': group,
            'tone': tone_for(group.pk),
            'people': [person(m.user) for m in members[:4]],
            'extra': max(len(members) - 4, 0),
            'count': len(members),
            'project': project,
            'progress': round(calculate_project_progress(project)) if project else None,
        })
    return cards


def status_board(projects, limit=3):
    """Tableau Kanban compact : les tâches de l'équipe par statut."""
    columns = []
    base = Task.objects.filter(project__in=projects).select_related('project').annotate(
        n_comments=Count('comments', distinct=True), n_files=Count('attachments', distinct=True),
    ).prefetch_related('assignments__project_member__group_member__user__profile')
    for code, label in Task.STATUS_CHOICES:
        qs = base.filter(status=code).order_by('deadline', 'title')
        tasks = []
        for task in qs[:limit]:
            assignees = [person(a.project_member.group_member.user) for a in task.assignments.all()]
            tasks.append({'task': task, 'people': assignees[:3], 'tone': tone_for(task.project.group_id),
                          'urgent': task.priority in ('high', 'urgent')})
        columns.append({'code': code, 'label': label, 'tasks': tasks, 'total': qs.count()})
    return columns


def collect_entries(projects, groups, period_start, period_end, selected_type):
    entries = []
    if selected_type in ('', 'meeting'):
        meetings = Meeting.objects.filter(
            Q(project__in=projects) | Q(group__in=groups), date__gte=period_start, date__lt=period_end,
        ).select_related('project', 'group').prefetch_related('attendances__group_member__user__profile')
        for meeting in meetings.distinct():
            group_id = meeting.project.group_id if meeting.project_id else meeting.group_id
            people = [person(a.group_member.user) for a in meeting.attendances.all()]
            entries.append({
                'kind': 'meeting', 'title': meeting.title, 'date': meeting.date,
                'start': meeting.start_time, 'end': meeting.end_time,
                'status': meeting.get_status_display(), 'cancelled': meeting.status == 'cancelled',
                'online': bool(meeting.meeting_link), 'place': meeting.location,
                'url': reverse('collaboration:meeting-detail', args=[meeting.pk]),
                'scope': meeting.project.title if meeting.project_id else meeting.group.name,
                'tone': tone_for(group_id), 'people': people[:3], 'extra': max(len(people) - 3, 0),
            })
    if selected_type in ('', 'task'):
        tasks = Task.objects.filter(project__in=projects, deadline__gte=period_start, deadline__lt=period_end) \
            .select_related('project')
        for task in tasks:
            entries.append({
                'kind': 'task', 'title': task.title, 'date': task.deadline, 'start': None, 'end': None,
                'status': task.get_status_display(), 'done': task.status == 'completed',
                'url': reverse('collaboration:task-detail', args=[task.pk]),
                'scope': task.project.title, 'tone': tone_for(task.project.group_id),
            })
    if selected_type in ('', 'milestone'):
        milestones = ProjectMilestone.objects.filter(project__in=projects, due_date__gte=period_start,
                                                     due_date__lt=period_end).select_related('project')
        for milestone in milestones:
            entries.append({
                'kind': 'milestone', 'title': milestone.title, 'date': milestone.due_date, 'start': None, 'end': None,
                'status': milestone.get_status_display(),
                'url': reverse('collaboration:project-detail', args=[milestone.project_id]),
                'scope': milestone.project.title, 'tone': tone_for(milestone.project.group_id),
            })
    return entries


def time_grid(days, entries):
    """Colonnes de la grille horaire : réunions positionnées, tâches/jalons « journée »."""
    timed = [e for e in entries if e['start']]
    first = min([_minutes(e['start']) for e in timed] + [8 * 60])
    last = max([_minutes(e['end']) for e in timed] + [18 * 60])
    start_hour, end_hour = first // 60, min(24, -(-last // 60))
    today = timezone.localdate()
    now = timezone.localtime()
    columns = []
    for day in days:
        day_entries = [e for e in entries if e['date'] == day]
        placed = []
        for e in sorted((e for e in day_entries if e['start']), key=lambda x: x['start']):
            top = (_minutes(e['start']) - start_hour * 60) * HOUR_PX / 60
            height = max((_minutes(e['end']) - _minutes(e['start'])) * HOUR_PX / 60, 62)
            # Chevauchement : décale la carte pour que les deux restent lisibles
            lane = sum(1 for p in placed if p['top'] < top + height and top < p['top'] + p['height'])
            placed.append({**e, 'top': round(top), 'height': round(height), 'lane': min(lane, 2)})
        columns.append({
            'date': day, 'is_today': day == today,
            'allday': [e for e in day_entries if not e['start']],
            'timed': placed,
        })
    now_top = None
    if any(c['is_today'] for c in columns) and start_hour * 60 <= _minutes(now) < end_hour * 60:
        now_top = round((_minutes(now) - start_hour * 60) * HOUR_PX / 60)
    hours = [time(h) for h in range(start_hour, end_hour)]
    return {'columns': columns, 'hours': hours, 'height': (end_hour - start_hour) * HOUR_PX,
            'now_top': now_top, 'hour_px': HOUR_PX}


def month_grid(days, entries, anchor):
    by_day = {d: [] for d in days}
    for e in entries:
        if e['date'] in by_day:
            by_day[e['date']].append(e)
    for items in by_day.values():
        items.sort(key=lambda e: (e['start'] or time.min, e['title']))
    today = timezone.localdate()
    cells = [{'date': d, 'events': by_day[d], 'is_today': d == today, 'outside': d.month != anchor.month} for d in days]
    return [cells[i:i + 7] for i in range(0, len(cells), 7)]
