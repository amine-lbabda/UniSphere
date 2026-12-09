from django.utils import timezone

from collaboration.models import GroupInvitation, GroupJoinRequest, GroupMember, Notification


def group_notifications(request):
    # Intégré à UniSphere : ces compteurs ne servent qu'aux pages /collaboration/.
    match = getattr(request, 'resolver_match', None)
    if not match or match.namespace != 'collaboration':
        return {}
    if not request.user.is_authenticated:
        return {'pending_group_invitations': 0, 'pending_group_requests': 0,
                'unread_notification_count': 0, 'recent_notifications': []}
    from collaboration.services.task_reminder_service import run_due_reminders_if_needed
    run_due_reminders_if_needed()
    now = timezone.now()
    pending_invitations = GroupInvitation.objects.filter(
        invited_user=request.user,
        status='pending',
    ).filter(expires_at__isnull=True) | GroupInvitation.objects.filter(
        invited_user=request.user,
        status='pending',
        expires_at__gt=now,
    )
    leader_groups = GroupMember.objects.filter(
        user=request.user, status='active', role='leader'
    ).values('group_id')
    pending_requests = GroupJoinRequest.objects.filter(
        group_id__in=leader_groups,
        status='pending',
        group__status__in=('open', 'full'),
    ).count()
    return {
        'pending_group_invitations': pending_invitations.count(),
        'pending_group_requests': pending_requests,
        'unread_notification_count': Notification.objects.filter(recipient=request.user, read_at__isnull=True).count(),
        'recent_notifications': Notification.objects.filter(recipient=request.user, read_at__isnull=True)[:5],
    }
