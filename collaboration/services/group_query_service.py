from django.db.models import Count, F, Q

from collaboration.models import Group


def get_all_groups(include_archived=False):
    groups = Group.objects.annotate(
        active_member_count=Count('members', filter=Q(members__status='active')),
    ).select_related('created_by').prefetch_related('members__user')
    if not include_archived:
        groups = groups.exclude(status='archived').filter(archived_at__isnull=True)
    return groups.order_by('-created_at')


def search_groups(keyword, include_archived=False):
    groups = get_all_groups(include_archived=include_archived)
    if not keyword or not keyword.strip():
        return groups
    keyword = keyword.strip()
    return groups.filter(Q(name__icontains=keyword) | Q(description__icontains=keyword))


def filter_groups(status=None, capacity=None, project=None, include_archived=False):
    groups = get_all_groups(include_archived=include_archived)
    valid_statuses = {value for value, _ in Group.STATUS_CHOICES}
    if status:
        if status not in valid_statuses:
            raise ValueError('Le statut du groupe est invalide.')
        groups = groups.filter(status=status)
    if capacity == 'available':
        groups = groups.filter(active_member_count__lt=F('max_members'))
    elif capacity == 'full':
        groups = groups.filter(active_member_count__gte=F('max_members'))
    elif capacity:
        raise ValueError('Le filtre de capacité est invalide.')
    if project == 'with':
        groups = groups.filter(project__isnull=False)
    elif project == 'without':
        groups = groups.filter(project__isnull=True)
    elif project:
        raise ValueError('Le filtre de projet est invalide.')
    return groups


def get_group_details(group_id, include_archived=True):
    groups = Group.objects.prefetch_related(
        'members__user', 'invitations', 'join_requests__user', 'activity__actor',
    )
    if not include_archived:
        groups = groups.exclude(status='archived').filter(archived_at__isnull=True)
    return groups.get(id=group_id)
