from django.contrib.contenttypes.models import ContentType

from collaboration.models import AuditLog


_SENSITIVE_KEYS = {'password', 'token', 'secret', 'authorization', 'credential'}


def _safe_value(value):
    if isinstance(value, dict):
        return {
            key: _safe_value(item)
            for key, item in value.items()
            if not any(sensitive in str(key).lower() for sensitive in _SENSITIVE_KEYS)
        }
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value]
    return value


def record_audit_event(
    actor, action, entity, summary, *,
    previous_value=None, new_value=None, group=None, project=None,
):
    related_meeting = getattr(entity, 'meeting', None)
    if group is None:
        if entity._meta.model_name == 'group':
            group = entity
        else:
            group = (
                getattr(entity, 'related_group', None)
                or getattr(entity, 'group', None)
                or (related_meeting.related_group if related_meeting else None)
            )
    if project is None:
        project = entity if entity._meta.model_name == 'project' else getattr(entity, 'project', None)
        if project is None and related_meeting:
            project = related_meeting.project
    if group is None and project is not None:
        group = project.group

    entity_label = f'{entity._meta.verbose_name} #{entity.pk}'
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        entity_type=ContentType.objects.get_for_model(entity, for_concrete_model=False),
        object_id=entity.pk,
        entity_label=str(entity_label)[:255],
        summary=str(summary)[:255],
        previous_value=_safe_value(previous_value or {}),
        new_value=_safe_value(new_value or {}),
        group=group,
        project=project,
    )
