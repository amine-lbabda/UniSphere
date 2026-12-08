import re

from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from collaboration.models import (Discussion, DiscussionMention, DiscussionReaction,
    GroupActivity, GroupMember, ProjectActivity, ProjectMember)


def _notify_mention(mention, discussion):
    from collaboration.services.notification_service import create_notification
    create_notification(mention.user, 'mention', 'Vous avez été mentionné',
        f'{discussion.author.get_username()} vous a mentionné dans une discussion.',
        related_object=discussion, related_url=(reverse('collaboration:group-discussions', args=[discussion.group_id]) if discussion.group_id
            else reverse('collaboration:project-discussions', args=[discussion.project_id])),
        event_key=f'discussion-mention:{mention.pk}')


def can_access_scope(user, *, group=None, project=None):
    if (group is None) == (project is None):
        return False
    group = project.group if project else group
    if not GroupMember.objects.filter(group=group, user=user, status='active').exists():
        return False
    if project and not GroupMember.objects.filter(group=group, user=user, role='leader', status='active').exists():
        return ProjectMember.objects.filter(project=project, group_member__user=user, group_member__status='active').exists()
    return True


def _authorized_discussion(user, discussion):
    return can_access_scope(user, group=discussion.group, project=discussion.project)


@transaction.atomic
def create_discussion(user, body, *, group=None, project=None, parent=None):
    if parent:
        if not _authorized_discussion(user, parent):
            raise ValueError('Vous ne pouvez pas accéder à cette discussion.')
        group, project = parent.group, parent.project
    if not can_access_scope(user, group=group, project=project):
        raise ValueError('Vous devez être membre actif de cet espace pour publier.')
    body = (body or '').strip()
    if not body or len(body) > 10000:
        raise ValueError('Le message doit contenir entre 1 et 10000 caractères.')
    discussion = Discussion.objects.create(group=group, project=project, author=user, parent=parent, body=body)
    usernames = set(re.findall(r'@([A-Za-z0-9_.-]{1,150})', body))
    if usernames:
        # Fetch mentions only from users authorized in the discussion scope.
        from django.contrib.auth import get_user_model
        users = get_user_model().objects.filter(username__in=usernames)
        for mentioned in users:
            if can_access_scope(mentioned, group=group, project=project) and mentioned.pk != user.pk:
                mention, created = DiscussionMention.objects.get_or_create(discussion=discussion, user=mentioned)
                if created:
                    _notify_mention(mention, discussion)
    if not parent:
        if group:
            GroupActivity.objects.create(group=group, event_type='discussion_created', actor=user,
                description=f'{user.get_username()} a lancé une discussion.')
        else:
            ProjectActivity.objects.create(project=project, actor=user, event='discussion_created',
                description=f'{user.get_username()} a lancé une discussion.')
    return discussion


def edit_discussion(user, discussion, body):
    if not _authorized_discussion(user, discussion) or discussion.author_id != user.pk:
        raise ValueError('Vous pouvez uniquement modifier vos propres messages dans cet espace.')
    body = (body or '').strip()
    if not body or len(body) > 10000:
        raise ValueError('Le message doit contenir entre 1 et 10000 caractères.')
    discussion.body = body
    discussion.save(update_fields=['body', 'updated_at'])
    discussion.mentions.clear()
    # Re-run mention extraction by creating only valid, in-scope mention rows.
    usernames = set(re.findall(r'@([A-Za-z0-9_.-]{1,150})', body))
    from django.contrib.auth import get_user_model
    for mentioned in get_user_model().objects.filter(username__in=usernames):
        if mentioned.pk != user.pk and can_access_scope(mentioned, group=discussion.group, project=discussion.project):
            mention, created = DiscussionMention.objects.get_or_create(discussion=discussion, user=mentioned)
            if created:
                _notify_mention(mention, discussion)
    return discussion


def delete_discussion(user, discussion):
    if not _authorized_discussion(user, discussion) or discussion.author_id != user.pk:
        raise ValueError('Vous pouvez uniquement supprimer vos propres messages dans cet espace.')
    discussion.delete()


def pin_discussion(user, discussion, pinned=True):
    if not _authorized_discussion(user, discussion):
        raise ValueError('Vous ne pouvez pas accéder à cette discussion.')
    group = discussion.project.group if discussion.project else discussion.group
    if not GroupMember.objects.filter(group=group, user=user, role='leader', status='active').exists():
        raise ValueError('Seul le leader du groupe peut épingler une discussion.')
    discussion.is_pinned = pinned
    discussion.pinned_by = user if pinned else None
    discussion.pinned_at = timezone.now() if pinned else None
    discussion.save(update_fields=['is_pinned', 'pinned_by', 'pinned_at', 'updated_at'])
    return discussion


def toggle_discussion_reaction(user, discussion, reaction):
    if not _authorized_discussion(user, discussion):
        raise ValueError('Vous ne pouvez pas accéder à cette discussion.')
    if reaction not in dict(DiscussionReaction.REACTION_CHOICES):
        raise ValueError('Cette réaction n’est pas disponible.')
    existing = DiscussionReaction.objects.filter(discussion=discussion, user=user, reaction=reaction).first()
    if existing:
        existing.delete()
        return False
    DiscussionReaction.objects.create(discussion=discussion, user=user, reaction=reaction)
    return True
