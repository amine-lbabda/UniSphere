from collections import defaultdict
from datetime import date

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils.formats import date_format
from django.utils import timezone

from collaboration.models import (
    ProjectActivity,
    ProjectMember,
    ProjectMilestone,
    Task,
    TaskActivity,
)


def _month_start(value):
    return value.replace(day=1)


def _next_month(value):
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def _previous_month(value):
    if value.month == 1:
        return date(value.year - 1, 12, 1)
    return date(value.year, value.month - 1, 1)


def get_project_analytics(project):
    today = timezone.localdate()
    tasks = Task.objects.filter(project=project)
    task_totals = tasks.aggregate(
        total=Count('pk'),
        completed=Count('pk', filter=Q(status='completed')),
        todo=Count('pk', filter=Q(status='todo')),
        in_progress=Count('pk', filter=Q(status='in_progress')),
        review=Count('pk', filter=Q(status='review')),
    )
    task_totals['progress'] = round(
        task_totals['completed'] * 100 / task_totals['total'], 2
    ) if task_totals['total'] else 0

    overdue_tasks = tasks.filter(deadline__lt=today).exclude(status='completed')
    task_totals['overdue'] = overdue_tasks.count()

    milestones = ProjectMilestone.objects.filter(project=project)
    milestone_totals = milestones.aggregate(
        total=Count('pk'),
        completed=Count('pk', filter=Q(status='completed')),
        in_progress=Count('pk', filter=Q(status='in_progress')),
        pending=Count('pk', filter=Q(status='pending')),
    )
    milestone_totals['progress'] = round(
        milestone_totals['completed'] * 100 / milestone_totals['total'], 2
    ) if milestone_totals['total'] else 0

    upcoming = [
        {'title': task.title, 'kind': 'Tâche', 'deadline': task.deadline}
        for task in tasks.filter(deadline__gte=today).exclude(status='completed').order_by('deadline')[:10]
    ]
    upcoming.extend(
        {'title': milestone.title, 'kind': 'Jalon', 'deadline': milestone.due_date}
        for milestone in milestones.filter(due_date__gte=today).exclude(status='completed').order_by('due_date')[:10]
    )
    upcoming.sort(key=lambda item: (item['deadline'], item['title']))

    month_start = _month_start(today)
    for _ in range(5):
        month_start = _previous_month(month_start)
    month_end = _next_month(_month_start(today))
    monthly_activity = defaultdict(int)
    project_activity = ProjectActivity.objects.filter(
        project=project, created_at__date__gte=month_start, created_at__date__lt=month_end
    ).annotate(month=TruncMonth('created_at')).values('month').annotate(total=Count('pk'))
    task_activity = TaskActivity.objects.filter(
        task__project=project, created_at__date__gte=month_start, created_at__date__lt=month_end
    ).annotate(month=TruncMonth('created_at')).values('month').annotate(total=Count('pk'))
    for row in list(project_activity) + list(task_activity):
        monthly_activity[row['month'].strftime('%Y-%m')] += row['total']

    months = []
    current = month_start
    while current < month_end:
        months.append(current)
        current = _next_month(current)
    return {
        'task_totals': task_totals,
        'milestone_totals': milestone_totals,
        'upcoming_deadlines': upcoming[:10],
        'activity_labels': [date_format(month, 'M Y') for month in months],
        'activity_values': [monthly_activity[month.strftime('%Y-%m')] for month in months],
    }


def get_team_performance(projects, *, start_date=None, end_date=None):
    today = timezone.localdate()
    task_filter = Q()
    if start_date:
        task_filter &= Q(task_assignments__task__deadline__gte=start_date)
    if end_date:
        task_filter &= Q(task_assignments__task__deadline__lte=end_date)
    assigned_tasks = (
        Q(task_assignments__task__isnull=False)
        & Q(task_assignments__task__project_id=F('project_id'))
        & task_filter
    )
    member_rows = ProjectMember.objects.filter(
        project__in=projects, group_member__status='active'
    ).select_related(
        'project', 'group_member__user', 'role'
    ).annotate(
        tasks_assigned=Count(
            'task_assignments__task', filter=assigned_tasks, distinct=True
        ),
        tasks_completed=Count(
            'task_assignments__task',
            filter=assigned_tasks & Q(task_assignments__task__status='completed'),
            distinct=True,
        ),
        tasks_overdue=Count(
            'task_assignments__task',
            filter=assigned_tasks & Q(task_assignments__task__deadline__lt=today)
            & ~Q(task_assignments__task__status='completed'),
            distinct=True,
        ),
    ).order_by('group_member__user__username', 'project__title')

    task_rows = Task.objects.filter(project__in=projects)
    if start_date:
        task_rows = task_rows.filter(deadline__gte=start_date)
    if end_date:
        task_rows = task_rows.filter(deadline__lte=end_date)
    hour_totals = task_rows.aggregate(
        estimated=Sum('estimated_hours'),
        actual=Sum('actual_hours'),
        tracked_tasks=Count('pk', filter=Q(actual_hours__isnull=False)),
    )
    return {
        'members': member_rows,
        'hour_totals': hour_totals,
        'has_time_tracking': bool(hour_totals['tracked_tasks']),
    }
