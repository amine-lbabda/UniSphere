from django.db import transaction
from django.utils import timezone

from collaboration.models import ConversationParticipant, DirectConversation, DirectMessage
from collaboration.models import GroupMember


@transaction.atomic
def same_class(user, other_user):
    """Deux étudiants de la même classe (« Mes collègues ») peuvent s'écrire."""
    from ..levels import student_level
    level = student_level(user)
    return bool(level) and level == student_level(other_user) and other_user.is_active


def get_or_create_conversation(user, other_user):
    if not other_user or user.pk == other_user.pk:
        raise ValueError('Choisissez une autre personne pour démarrer une conversation.')
    shared_ids = GroupMember.objects.filter(user=user, status='active', group__archived_at__isnull=True).values_list('group_id', flat=True)
    if not (GroupMember.objects.filter(user=other_user, status='active', group_id__in=shared_ids).exists()
            or same_class(user, other_user)):
        raise ValueError('Les messages directs sont réservés aux camarades de classe et aux membres d’un même groupe actif.')
    low, high = sorted((user.pk, other_user.pk))
    conversation, _ = DirectConversation.objects.get_or_create(pair_key=f'{low}:{high}')
    ConversationParticipant.objects.get_or_create(conversation=conversation, user=user)
    ConversationParticipant.objects.get_or_create(conversation=conversation, user=other_user)
    return conversation


def user_conversation(user, conversation_id):
    return DirectConversation.objects.filter(pk=conversation_id, memberships__user=user).distinct().first()


@transaction.atomic
def send_direct_message(user, conversation, body):
    if not conversation.memberships.filter(user=user).exists():
        raise ValueError('Cette conversation ne vous est pas accessible.')
    body = (body or '').strip()
    if not body or len(body) > 10000:
        raise ValueError('Le message doit contenir entre 1 et 10000 caractères.')
    message = DirectMessage.objects.create(conversation=conversation, sender=user, body=body)
    conversation.save(update_fields=['updated_at'])
    return message


def mark_conversation_read(user, conversation):
    if not conversation.memberships.filter(user=user).exists():
        raise ValueError('Cette conversation ne vous est pas accessible.')
    ConversationParticipant.objects.filter(conversation=conversation, user=user).update(last_read_at=timezone.now())
