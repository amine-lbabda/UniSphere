"""
Projets d'équipe vus depuis les tableaux de bord globaux (étudiant, enseignant,
administrateur). Uniquement des données enregistrées : sans groupe ni projet,
les compteurs valent 0 et les listes sont vides.

* étudiant      : ses groupes, ses projets, SES tâches, ses réunions ;
* enseignant    : les groupes et projets des classes qui lui sont affectées ;
* administrateur : tout le campus.
"""
from django.db.models import Count, Q
from django.urls import reverse
from datetime import timedelta

from django.utils import timezone

from .levels import visible_levels
from .models import Group, GroupInvitation, Meeting, Project, Task
from .services.project_progress_service import calculate_project_progress

OPEN_TASK = ('todo', 'in_progress', 'review')


def _projects_for(user, space):
    projects = Project.objects.filter(archived_at__isnull=True).select_related('group')
    if space == 'student':
        return projects.filter(group__members__user=user, group__members__status='active').distinct()
    levels = visible_levels(user)
    if levels is None:
        return projects
    return projects.filter(group__academic_level__in=levels)


def _groups_for(user, space):
    groups = Group.objects.exclude(status='archived').filter(archived_at__isnull=True)
    if space == 'student':
        return groups.filter(members__user=user, members__status='active').distinct()
    levels = visible_levels(user)
    return groups if levels is None else groups.filter(academic_level__in=levels)


def team_snapshot(user, space, *, limit=4):
    today = timezone.localdate()
    projects = _projects_for(user, space)
    groups = _groups_for(user, space)
    tasks = Task.objects.filter(project__in=projects)
    if space == 'student':
        tasks = tasks.filter(assignments__project_member__group_member__user=user,
                             assignments__project_member__group_member__status='active').distinct()
    open_tasks = tasks.filter(status__in=OPEN_TASK)
    overdue = open_tasks.filter(deadline__lt=today)
    meetings = (Meeting.objects.filter(project__in=projects, date__gte=today, status='scheduled')
                .select_related('project').order_by('date', 'start_time'))

    cards = []
    for project in projects.annotate(n_tasks=Count('tasks')).order_by('deadline')[:limit]:
        cards.append({
            'project': project,
            'progress': round(calculate_project_progress(project)),
            'days_left': (project.deadline - today).days,
            # L'enseignant / l'admin n'est pas membre : il consulte la fiche du groupe
            # (lisible pour sa classe) plutôt que le projet réservé aux membres.
            'url': reverse('collaboration:project-detail', args=[project.pk]) if space == 'student'
            else reverse('collaboration:group-detail', args=[project.group_id]),
            'level': project.group.academic_level,
        })
    progress = [calculate_project_progress(p) for p in projects.filter(status='in_progress')]
    return {
        'group_count': groups.count(),
        'project_count': projects.count(),
        'active_count': projects.filter(status='in_progress').count(),
        'avg_progress': round(sum(progress) / len(progress)) if progress else None,
        'open_task_count': open_tasks.count(),
        'overdue_count': overdue.count(),
        'my_tasks': list(open_tasks.select_related('project').order_by('deadline')[:limit]),
        'next_meeting': meetings.first(),
        'meeting_count_week': meetings.filter(date__lte=today + timedelta(days=7)).count(),
        'invitations': GroupInvitation.objects.filter(invited_user=user, status='pending').count()
        if space == 'student' else 0,
        'projects': cards,
        'today': today,
    }
