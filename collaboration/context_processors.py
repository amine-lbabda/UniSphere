from django.utils import timezone
from django.utils.functional import SimpleLazyObject

from collaboration.models import GroupInvitation, GroupJoinRequest, GroupMember, Notification


def group_notifications(request):
    if not request.user.is_authenticated:
        return {'pending_group_invitations': 0, 'pending_group_requests': 0,
                'unread_notification_count': 0, 'recent_notifications': []}
    now = timezone.now()
    return {
        'pending_group_invitations': SimpleLazyObject(
            lambda: (
                GroupInvitation.objects.filter(
                    invited_user=request.user, status='pending',
                ).filter(expires_at__isnull=True)
                | GroupInvitation.objects.filter(
                    invited_user=request.user, status='pending', expires_at__gt=now,
                )
            ).count()
        ),
        'pending_group_requests': SimpleLazyObject(
            lambda: GroupJoinRequest.objects.filter(
                group__members__user=request.user,
                group__members__status='active',
                group__members__role='leader',
                status='pending',
                group__status__in=('open', 'full'),
            ).distinct().count()
        ),
        'unread_notification_count': SimpleLazyObject(
            lambda: Notification.objects.filter(
                recipient=request.user, read_at__isnull=True,
            ).count()
        ),
        'recent_notifications': SimpleLazyObject(
            lambda: list(Notification.objects.filter(
                recipient=request.user, read_at__isnull=True,
            )[:5])
        ),
    }
