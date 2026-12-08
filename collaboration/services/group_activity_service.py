from collaboration.models import GroupActivity


def record_group_activity(group, event_type, description, actor=None, subject=None):
    return GroupActivity.objects.create(
        group=group,
        event_type=event_type,
        description=description,
        actor=actor,
        subject=subject,
    )
