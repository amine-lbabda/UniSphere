from django.utils import timezone

from collaboration.models import ProjectActivity, ProjectMilestone, Task
from collaboration.services.project_progress_service import calculate_project_progress
from collaboration.services.deadline_service import get_overdue_tasks, get_upcoming_tasks
from collaboration.services.workload_service import get_member_workload


def get_project_dashboard(project):
    tasks = Task.objects.filter(project=project)
    stats = {key: tasks.filter(status=value).count() for key, value in (
        ('completed', 'completed'), ('in_progress', 'in_progress'), ('todo', 'todo'), ('review', 'review'))}
    stats['total'] = tasks.count()
    overdue = get_overdue_tasks(project)
    upcoming = get_upcoming_tasks(project)
    today = timezone.localdate()
    overdue_milestones = ProjectMilestone.objects.filter(project=project, due_date__lt=today).exclude(status='completed')
    # Actual overdue work means delayed. Before that, compare completion to the elapsed share of
    # the project's own date range; falling behind that pace is at risk.
    if (project.deadline < today and stats['completed'] < stats['total']) or overdue.exists() or overdue_milestones.exists():
        health = 'delayed'
    else:
        duration = max(1, (project.deadline - project.start_date).days)
        elapsed = min(duration, max(0, (today - project.start_date).days))
        expected_progress = elapsed / duration * 100
        health = 'at_risk' if calculate_project_progress(project) < expected_progress else 'on_track'
    return {
        'project': project, 'progress': calculate_project_progress(project),
        'task_statistics': stats, 'overdue_tasks': overdue, 'overdue_count': overdue.count(),
        'upcoming_tasks': upcoming, 'upcoming_count': upcoming.count(),
        'workload': get_member_workload(project), 'health': health,
        'milestones': ProjectMilestone.objects.filter(project=project),
        'overdue_milestones': overdue_milestones,
        'recent_activity': ProjectActivity.objects.filter(project=project).select_related('actor')[:10],
    }
