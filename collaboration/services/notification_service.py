from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from collaboration.models import Notification


def create_notification(recipient=None, category=None, title='', description='', *, recipient_id=None,
                       related_object=None, related_url='', event_key):
    """Create one in-app notification per recipient and source event."""
    content_type = ContentType.objects.get_for_model(related_object) if related_object is not None else None
    object_id = related_object.pk if related_object is not None else None
    lookup = {'recipient_id': recipient_id} if recipient_id is not None else {'recipient': recipient}
    notification, created = Notification.objects.get_or_create(
        **lookup,
        event_key=str(event_key)[:180],
        defaults={
            'category': category,
            'title': title[:180],
            'description': description[:500],
            'content_type': content_type,
            'object_id': object_id,
            'related_url': related_url[:300],
        },
    )
    return notification, created


def mark_notification_read(notification):
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=['read_at'])
    return notification


def mark_all_notifications_read(user):
    return Notification.objects.filter(recipient=user, read_at__isnull=True).update(read_at=timezone.now())
