from datetime import timedelta

from django.db.models import Count, Sum

from collaboration.models import ProjectMember, TaskAssignment


def get_member_workload(project):
    """Return open-task effort and weekly planned load per project member.

    Weekly load is estimated effort divided over each task's scheduled span. An
    overload is reported only when a member has an explicitly recorded capacity.
    """
    project_members = ProjectMember.objects.filter(project=project, group_member__status='active').select_related(
        'group_member__user', 'role')
    result = []
    for member in project_members:
        assignments = TaskAssignment.objects.filter(project_member=member).exclude(task__status='completed').select_related('task')
        stats = assignments.aggregate(total_tasks=Count('id'), total_hours=Sum('task__estimated_hours'))
        weekly_load = 0.0
        for assignment in assignments:
            task = assignment.task
            if task.estimated_hours is None:
                continue
            span_days = max(1, (task.deadline - (task.start_date or task.deadline)).days + 1)
            weeks = max(1, span_days / 7)
            weekly_load += float(task.estimated_hours) / weeks
        capacity = float(member.weekly_capacity_hours) if member.weekly_capacity_hours is not None else None
        result.append({
            'project_member_id': member.pk,
            'member': member.group_member.user, 'role': member.role.name,
            'total_tasks': stats['total_tasks'], 'total_hours': stats['total_hours'] or 0,
            'weekly_load': round(weekly_load, 2), 'weekly_capacity': capacity,
            'overloaded': capacity is not None and weekly_load > capacity,
        })
    return result
