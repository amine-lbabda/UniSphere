"""Statistiques individuelles et d'équipe, déséquilibre de charge, progression dans le temps
et rapport de contribution. Toutes les valeurs viennent des données réelles (aucune estimation
inventée) : quand une donnée manque, la valeur vaut None et l'interface l'indique."""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from collaboration.models import (ContributionEvaluation, Discussion, GroupActivity, MeetingAttendance,
    ProjectActivity, ProjectMember, Task, TaskAssignment, TaskComment)

WEEKS = 8
OVERLOAD_RATIO = 1.5
UNDERLOAD_RATIO = 0.5


def _week_start(day):
    return day - timedelta(days=day.weekday())


def _avg(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def _rate(part, total):
    return round(part / total * 100) if total else None


def _meeting_scope(project):
    return Q(meeting__project=project) | Q(meeting__group=project.group)


def member_insights(project_members, *, start_date=None, end_date=None, today=None):
    """Un dictionnaire par ProjectMember (clé : pk) avec ses indicateurs individuels."""
    today = today or timezone.localdate()
    first_week = _week_start(today) - timedelta(weeks=WEEKS - 1)
    week_starts = [first_week + timedelta(weeks=i) for i in range(WEEKS)]
    result = {}
    for member in project_members:
        project, user = member.project, member.group_member.user
        tasks = Task.objects.filter(assignments__project_member=member, project=project).distinct()
        if start_date:
            tasks = tasks.filter(deadline__gte=start_date)
        if end_date:
            tasks = tasks.filter(deadline__lte=end_date)
        tasks = list(tasks)
        completed = [t for t in tasks if t.status == 'completed']
        durations = []
        for task in completed:
            if task.completed_at:
                begin = task.start_date or timezone.localdate(task.created_at)
                durations.append(max(0, (timezone.localdate(task.completed_at) - begin).days))
        estimated = [float(t.estimated_hours) for t in tasks if t.estimated_hours is not None]
        actual = [float(t.actual_hours) for t in tasks if t.actual_hours is not None]

        discussions = Discussion.objects.filter(author=user).filter(Q(project=project) | Q(group=project.group))
        comments = TaskComment.objects.filter(author=user, task__project=project)
        if start_date:
            discussions = discussions.filter(created_at__date__gte=start_date)
            comments = comments.filter(created_at__date__gte=start_date)
        if end_date:
            discussions = discussions.filter(created_at__date__lte=end_date)
            comments = comments.filter(created_at__date__lte=end_date)

        attendances = MeetingAttendance.objects.filter(_meeting_scope(project), group_member=member.group_member).exclude(presence='')
        noted = attendances.count()
        present = attendances.filter(presence__in=('present', 'late')).count()

        received = ContributionEvaluation.objects.filter(project=project, project_member=member,
            participation_score__isnull=False)
        peers = [e.overall_score for e in received if not e.is_self_assessment]
        own = next((e.overall_score for e in received if e.is_self_assessment), None)

        weekly = [0] * WEEKS
        for task in completed:
            if task.completed_at:
                day = timezone.localdate(task.completed_at)
                if day >= first_week:
                    index = (day - first_week).days // 7
                    if 0 <= index < WEEKS:
                        weekly[index] += 1
        peak = max(weekly) or 1

        result[member.pk] = {
            'tasks_total': len(tasks),
            'tasks_completed': len(completed),
            'tasks_overdue': sum(1 for t in tasks if t.status != 'completed' and t.deadline < today),
            'avg_completion_days': _avg(durations),
            'estimated_hours': round(sum(estimated), 2) if estimated else None,
            'actual_hours': round(sum(actual), 2) if actual else None,
            'hours_gap': round(sum(actual) - sum(estimated), 2) if estimated and actual else None,
            'discussions': discussions.count(),
            'comments': comments.count(),
            'contributions': discussions.count() + comments.count(),
            'meetings_noted': noted,
            'meetings_present': present,
            'attendance_rate': _rate(present, noted),
            'peer_score': _avg(peers),
            'peer_count': len(peers),
            'self_score': own,
            'weekly': [{'week': week, 'count': count, 'height': round(count / peak * 100)}
                       for week, count in zip(week_starts, weekly)],
            'weekly_total': sum(weekly),
        }
    return result


def team_insights(projects, insights, *, start_date=None, end_date=None, today=None):
    """Indicateurs d'équipe pour la sélection de projets."""
    today = today or timezone.localdate()
    tasks = Task.objects.filter(project__in=projects)
    if start_date:
        tasks = tasks.filter(deadline__gte=start_date)
    if end_date:
        tasks = tasks.filter(deadline__lte=end_date)
    total = tasks.count()
    completed = tasks.filter(status='completed').count()
    delayed = tasks.exclude(status='completed').filter(deadline__lt=today).count()

    attendance = MeetingAttendance.objects.filter(
        Q(meeting__project__in=projects) | Q(meeting__group__project__in=projects)).exclude(presence='')
    noted = attendance.count()
    present = attendance.filter(presence__in=('present', 'late')).count()

    members = list(insights.values())
    active = sum(1 for row in members if row['tasks_completed'] or row['contributions'] or row['meetings_present'])
    since = today - timedelta(days=30)
    activity = (ProjectActivity.objects.filter(project__in=projects, created_at__date__gte=since).count()
                + GroupActivity.objects.filter(group__project__in=projects, created_at__date__gte=since).count())
    return {
        'total_tasks': total,
        'completed_tasks': completed,
        'completion_rate': _rate(completed, total),
        'delayed_tasks': delayed,
        'attendance_rate': _rate(present, noted),
        'meetings_noted': noted,
        'participating_members': active,
        'member_count': len(members),
        'participation_rate': _rate(active, len(members)),
        'recent_activity': activity,
    }


def workload_imbalance(project):
    """Compare la charge ouverte de chaque membre à la moyenne de l'équipe.
    Base : heures estimées des tâches ouvertes si elles sont renseignées, sinon nombre de tâches ouvertes."""
    members = list(ProjectMember.objects.filter(project=project, group_member__status='active')
                   .select_related('group_member__user'))
    if len(members) < 2:
        return {'basis': None, 'members': [], 'alerts': [], 'balanced': None}
    open_assignments = TaskAssignment.objects.filter(project_member__in=members).exclude(task__status='completed').select_related('task')
    hours = {m.pk: 0.0 for m in members}
    counts = {m.pk: 0 for m in members}
    has_hours = False
    for assignment in open_assignments:
        counts[assignment.project_member_id] += 1
        if assignment.task.estimated_hours is not None:
            has_hours = True
            hours[assignment.project_member_id] += float(assignment.task.estimated_hours)
    load = hours if has_hours else counts
    total = sum(load.values())
    if not total:
        return {'basis': None, 'members': [], 'alerts': [], 'balanced': None}
    mean = total / len(members)
    rows, alerts = [], []
    for member in members:
        value = load[member.pk]
        ratio = value / mean if mean else 0
        status = 'over' if ratio > OVERLOAD_RATIO else ('under' if ratio < UNDERLOAD_RATIO else 'ok')
        row = {'member': member.group_member.user, 'value': round(value, 1), 'share': round(value / total * 100),
               'ratio': round(ratio, 2), 'status': status}
        rows.append(row)
        if status != 'ok':
            alerts.append(row)
    return {'basis': 'heures estimées' if has_hours else 'tâches ouvertes', 'members': rows,
            'alerts': alerts, 'balanced': not alerts, 'mean': round(mean, 1)}


def contribution_report_rows(project):
    """Lignes du rapport de contribution (CSV) d'un projet."""
    members = list(ProjectMember.objects.filter(project=project, group_member__status='active')
                   .select_related('project__group', 'group_member__user', 'role')
                   .order_by('group_member__user__username'))
    insights = member_insights(members)
    header = ['Membre', 'Rôle', 'Tâches attribuées', 'Terminées', 'En retard', 'Délai moyen (jours)',
              'Heures estimées', 'Heures réelles', 'Messages de discussion', 'Commentaires de tâche',
              'Réunions notées', 'Présences', 'Taux de présence (%)', 'Note des pairs (/5)', 'Auto-évaluation (/5)']
    rows = []
    for member in members:
        data = insights[member.pk]
        user = member.group_member.user
        rows.append([user.get_full_name() or user.get_username(), member.role.name, data['tasks_total'],
                     data['tasks_completed'], data['tasks_overdue'], _blank(data['avg_completion_days']),
                     _blank(data['estimated_hours']), _blank(data['actual_hours']), data['discussions'],
                     data['comments'], data['meetings_noted'], data['meetings_present'],
                     _blank(data['attendance_rate']), _blank(data['peer_score']), _blank(data['self_score'])])
    return header, rows


def _blank(value):
    return '' if value is None else value
