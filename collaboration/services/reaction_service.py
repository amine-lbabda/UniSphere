"""Réactions emoji (commentaires de tâche, messages privés) et mentions dans les commentaires."""
import re

from django.urls import reverse

from collaboration.models import DiscussionReaction, GroupMember

REACTIONS = [value for value, _ in DiscussionReaction.REACTION_CHOICES]
MENTION_RE = re.compile(r'@([A-Za-z0-9_.-]{1,150})')


def toggle_reaction(model, target_field, target, user, reaction):
    """Ajoute la réaction, ou la retire si l'utilisateur l'avait déjà mise. Renvoie True si ajoutée."""
    if reaction not in REACTIONS:
        raise ValueError('Cette réaction n’est pas disponible.')
    lookup = {target_field: target, 'user': user, 'reaction': reaction}
    existing = model.objects.filter(**lookup).first()
    if existing:
        existing.delete()
        return False
    model.objects.create(**lookup)
    return True


def attach_reaction_summary(items, user):
    """Ajoute item.reaction_summary = [{'emoji', 'count', 'mine'}] (réactions préchargées)."""
    for item in items:
        rows = list(item.reactions.all())
        item.reaction_summary = [
            {'emoji': emoji, 'count': sum(1 for r in rows if r.reaction == emoji),
             'mine': any(r.reaction == emoji and r.user_id == user.pk for r in rows)}
            for emoji in REACTIONS
        ]
    return items


def notify_task_comment_mentions(comment, author):
    """@identifiant dans un commentaire de tâche : notifie les membres actifs du groupe du projet."""
    from django.contrib.auth import get_user_model

    from collaboration.services.notification_service import create_notification

    usernames = set(MENTION_RE.findall(comment.body or ''))
    if not usernames:
        return []
    group = comment.task.project.group
    allowed = set(GroupMember.objects.filter(group=group, status='active').values_list('user_id', flat=True))
    notified = []
    for mentioned in get_user_model().objects.filter(username__in=usernames, is_active=True):
        if mentioned.pk == author.pk or mentioned.pk not in allowed:
            continue
        _, created = create_notification(
            mentioned, 'mention', 'Vous avez été mentionné',
            f'{author.get_username()} vous a mentionné dans un commentaire de « {comment.task.title} ».',
            related_object=comment.task,
            related_url=reverse('collaboration:task-detail', args=[comment.task_id]) + f'#comment-{comment.pk}',
            event_key=f'task-comment-mention:{comment.pk}:{mentioned.pk}')
        if created:
            notified.append(mentioned)
    return notified
