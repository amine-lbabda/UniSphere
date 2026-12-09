
#Part 1 — Gestion des groupes
from django.db import models
from django.db.models import Q
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.validators import FileExtensionValidator
from django.core.exceptions import ValidationError
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
import os
import uuid


class Group(models.Model):

    STATUS_CHOICES = [
        ('open', 'Ouvert'),
        ('full', 'Complet'),
        ('closed', 'Fermé'),
        ('archived', 'Archivé'),
    ]

    name = models.CharField(max_length=100)

    description = models.TextField(blank=True, null=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_groups'
    )

    max_members = models.PositiveIntegerField(default=5)

    # Classe du groupe (ex. 2A, 3INFO-SE) : seuls les étudiants de ce niveau
    # le voient et le rejoignent. Vide = groupe d'encadrement (enseignant/admin).
    academic_level = models.CharField('Niveau', max_length=30, blank=True, default='', db_index=True)

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='open'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='archived_groups',
    )

    def __str__(self):
        return self.name

    def get_active_members_count(self):
        return self.members.filter(status='active').count()

    def is_full(self):
        return self.get_active_members_count() >= self.max_members
    class Meta:
        verbose_name = "Groupe"
        verbose_name_plural = "Groupes"
        ordering = ['-created_at']

    

class GroupMember(models.Model):

    ROLE_CHOICES = [
        ('leader', 'Responsable'),
        ('member', 'Membre'),
    ]

    STATUS_CHOICES = [
        ('active', 'Actif'),
        ('pending', 'En attente'),
        ('left', 'Parti'),
    ]

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name='members'
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='group_memberships'
    )

    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
        default='member'
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='active'
    )

    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('group', 'user')
        verbose_name = "Membre du groupe"
        verbose_name_plural = "Membres du groupe"

    def __str__(self):
        return f"{self.user} - {self.group}"

    
class GroupInvitation(models.Model):

    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('accepted', 'Acceptée'),
        ('rejected', 'Refusée'),
        ('expired', 'Expirée'),
    ]

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name='invitations'
    )

    invited_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='received_group_invitations'
    )

    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_group_invitations'
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='pending'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    responded_at = models.DateTimeField(
        null=True,
        blank=True
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        verbose_name = "Invitation de groupe"
        verbose_name_plural = "Invitations de groupe"
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['group', 'invited_user'],
                condition=Q(status='pending'),
                name='unique_pending_group_invitation',
            ),
        ]

    def __str__(self):
        return f"{self.invited_user} - {self.group} ({self.status})"


class GroupJoinRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('accepted', 'Acceptée'),
        ('rejected', 'Refusée'),
    ]

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='join_requests')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='group_join_requests')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_group_join_requests',
    )

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['group', 'user'], condition=Q(status='pending'),
                name='unique_pending_group_join_request',
            ),
        ]
        verbose_name = 'Demande d’adhésion'
        verbose_name_plural = 'Demandes d’adhésion'

    def __str__(self):
        return f'{self.user} → {self.group} ({self.status})'


class GroupActivity(models.Model):
    EVENT_CHOICES = [
        ('group_created', 'Groupe créé'),
        ('member_joined', 'Membre ajouté'),
        ('member_left', 'Membre parti'),
        ('invitation_sent', 'Invitation envoyée'),
        ('invitation_accepted', 'Invitation acceptée'),
        ('invitation_rejected', 'Invitation refusée'),
        ('invitation_expired', 'Invitation expirée'),
        ('join_requested', 'Demande d’adhésion'),
        ('join_request_accepted', 'Demande acceptée'),
        ('join_request_rejected', 'Demande refusée'),
        ('role_changed', 'Rôle modifié'),
        ('leadership_transferred', 'Leadership transféré'),
        ('group_archived', 'Groupe archivé'),
        ('group_restored', 'Groupe restauré'),
        ('discussion_created', 'Discussion créée'),
        ('meeting_created', 'Réunion créée'),
        ('meeting_updated', 'Réunion modifiée'),
        ('meeting_cancelled', 'Réunion annulée'),
        ('meeting_deleted', 'Réunion supprimée'),
        ('meeting_participant_invited', 'Participant invité'),
        ('meeting_action_item_converted', 'Action convertie en tâche'),
        ('decision_created', 'Décision créée'),
        ('decision_updated', 'Décision modifiée'),
        ('decision_deleted', 'Décision supprimée'),
    ]

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='activity')
    event_type = models.CharField(max_length=32, choices=EVENT_CHOICES)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='group_activity_actions',
    )
    subject = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='group_activity_subjects',
    )
    description = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['group', '-created_at'], name='group_activity_recent_idx')]
        verbose_name = 'Événement du groupe'
        verbose_name_plural = 'Activités du groupe'


class AuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='collaboration_audit_events',
    )
    action = models.CharField(max_length=40)
    entity_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True)
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    entity = GenericForeignKey('entity_type', 'object_id')
    entity_label = models.CharField(max_length=255)
    summary = models.CharField(max_length=255)
    previous_value = models.JSONField(default=dict, blank=True)
    new_value = models.JSONField(default=dict, blank=True)
    group = models.ForeignKey(
        Group, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='audit_events',
    )
    project = models.ForeignKey(
        'Project', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='audit_events',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['group', '-created_at'], name='audit_group_recent_idx'),
            models.Index(fields=['project', '-created_at'], name='audit_project_recent_idx'),
            models.Index(fields=['entity_type', 'object_id'], name='audit_entity_lookup_idx'),
        ]


class TeamContract(models.Model):

    group = models.OneToOneField(
        Group,
        on_delete=models.CASCADE,
        related_name='contract'
    )

    rules = models.TextField()
    objectives = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name = "Charte d'équipe"
        verbose_name_plural = "Chartes d'équipe"
        ordering = ['-created_at']

    def __str__(self):
        return f"Contract - {self.group.name}"

class ContractAcceptance(models.Model):

    contract = models.ForeignKey(
        TeamContract,
        on_delete=models.CASCADE,
        related_name='acceptances'
    )

    member = models.ForeignKey(
        GroupMember,
        on_delete=models.CASCADE,
        related_name='contract_acceptances'
    )

    accepted = models.BooleanField(default=False)

    accepted_at = models.DateTimeField(
        null=True,
        blank=True
    )

    class Meta:
        unique_together = ('contract', 'member')
        verbose_name = "Approbation de la charte"
        verbose_name_plural = "Approbations de la charte"

    def __str__(self):
        return f"{self.member.user} - {self.contract.group.name}"

#2. Gestion des projets et tâches
class Project(models.Model):

    STATUS_CHOICES = [
        ('planning', 'Planification'),
        ('in_progress', 'En cours'),
        ('completed', 'Terminé'),
        ('cancelled', 'Annulé'),
    ]

    title = models.CharField(max_length=150)

    description = models.TextField(blank=True)

    group = models.OneToOneField(
        Group,
        on_delete=models.CASCADE,
        related_name='project'
    )

    start_date = models.DateField()

    deadline = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='planning'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='archived_projects'
    )
    class Meta:
        verbose_name = "Projet"
        verbose_name_plural = "Projets"
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class ProjectMilestone(models.Model):
    STATUS_CHOICES = [('pending', 'À venir'), ('in_progress', 'En cours'), ('completed', 'Terminé')]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='milestones')
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    start_date = models.DateField()
    due_date = models.DateField()
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['due_date', 'id']

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.due_date and self.start_date and self.due_date < self.start_date:
            raise ValidationError({'due_date': 'La date limite doit suivre la date de début.'})
        if self.project_id and self.start_date and self.start_date < self.project.start_date:
            raise ValidationError({'start_date': 'Le jalon ne peut pas commencer avant le projet.'})
        if self.project_id and self.due_date and self.due_date > self.project.deadline:
            raise ValidationError({'due_date': 'Le jalon ne peut pas dépasser la date limite du projet.'})


class ProjectActivity(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='activity')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    event = models.CharField(max_length=50)
    description = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class Discussion(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, null=True, blank=True, related_name='discussions')
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True, related_name='discussions')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='discussions')
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    body = models.TextField(max_length=10000)
    is_pinned = models.BooleanField(default=False)
    pinned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='pinned_discussions')
    pinned_at = models.DateTimeField(null=True, blank=True)
    mentions = models.ManyToManyField(settings.AUTH_USER_MODEL, through='DiscussionMention', related_name='mentioned_in_discussions')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_pinned', '-created_at']
        constraints = [models.CheckConstraint(condition=(Q(group__isnull=False, project__isnull=True) | Q(group__isnull=True, project__isnull=False)), name='discussion_one_scope')]


class DiscussionMention(models.Model):
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name='mention_records')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='discussion_mentions')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['discussion', 'user'], name='unique_discussion_mention')]


class DiscussionReaction(models.Model):
    REACTION_CHOICES = [('👍', '👍'), ('❤️', '❤️'), ('🎉', '🎉'), ('👀', '👀'), ('👏', '👏')]
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name='reactions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    reaction = models.CharField(max_length=8, choices=REACTION_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['discussion', 'user', 'reaction'], name='unique_discussion_reaction')]


class DirectConversation(models.Model):
    pair_key = models.CharField(max_length=64, unique=True)
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL, through='ConversationParticipant', related_name='direct_conversations')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ConversationParticipant(models.Model):
    conversation = models.ForeignKey(DirectConversation, on_delete=models.CASCADE, related_name='memberships')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='conversation_memberships')
    last_read_at = models.DateTimeField(null=True, blank=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['conversation', 'user'], name='unique_conversation_participant')]


class DirectMessage(models.Model):
    conversation = models.ForeignKey(DirectConversation, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='sent_direct_messages')
    body = models.TextField(max_length=10000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class ProjectTemplate(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    duration_days = models.PositiveIntegerField(default=30)
    structure = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='project_templates')
    created_at = models.DateTimeField(auto_now_add=True)

class ProjectRole(models.Model):

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='roles'
    )

    name = models.CharField(max_length=100)

    description = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['project', 'name'],
                name='unique_project_role'
            )
        ]
        verbose_name = "Rôle du projet"
        verbose_name_plural = "Rôles du projet"
        ordering = ['project__title', 'name']

    def __str__(self):
        return f"{self.name} - {self.project.title}"

class ProjectMember(models.Model):

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='members'
    )

    group_member = models.ForeignKey(
        GroupMember,
        on_delete=models.CASCADE,
        related_name='project_assignments'
    )

    role = models.ForeignKey(
        ProjectRole,
        on_delete=models.PROTECT,
        related_name='assigned_members'
    )

    assigned_at = models.DateTimeField(auto_now_add=True)
    weekly_capacity_hours = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0)])

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['project', 'group_member'],
                name='unique_project_member'
            )
        ]
        verbose_name = "Participant au projet"
        verbose_name_plural = "Participants au projet"
        ordering = ['project__title', 'role__name']

    def __str__(self):
        return f"{self.group_member.user} - {self.role.name}"
class Task(models.Model):

    STATUS_CHOICES = [
        ('todo', 'À faire'),
        ('in_progress', 'En cours'),
        ('review', 'À vérifier'),
        ('completed', 'Terminé'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Basse'),
        ('medium', 'Moyenne'),
        ('high', 'Haute'),
        ('urgent', 'Urgente'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='tasks'
    )

    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='todo'
    )

    priority = models.CharField(
        max_length=10,
        choices=PRIORITY_CHOICES,
        default='medium'
    )

    start_date = models.DateField()
    deadline = models.DateField()

    estimated_hours = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True
    )

    actual_hours = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0)])
    parent_task = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='subtasks')
    depends_on = models.ManyToManyField('self', symmetrical=False, blank=True,
        related_name='dependents')
    labels = models.ManyToManyField('TaskLabel', blank=True, related_name='tasks')
    recurrence = models.CharField(max_length=10, choices=[('none', 'Aucune'), ('daily', 'Quotidienne'),
        ('weekly', 'Hebdomadaire'), ('monthly', 'Mensuelle')], default='none', blank=True)
    recurrence_end = models.DateField(null=True, blank=True)
    original_task = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='recurrence_instances')
    recurrence_date = models.DateField(null=True, blank=True)
    source_meeting = models.ForeignKey('Meeting', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='created_tasks')

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_tasks'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField('Terminée le', null=True, blank=True)
    class Meta:
        verbose_name = "Tâche du projet"
        verbose_name_plural = "Tâches du projet"
        ordering = ['deadline']
        constraints = [models.UniqueConstraint(fields=['original_task', 'recurrence_date'],
            condition=Q(original_task__isnull=False), name='unique_recurring_task_date')]
    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        # Date de fin réelle : sert au temps moyen de réalisation et à la
        # progression individuelle dans le temps.
        if self.status == 'completed' and self.completed_at is None:
            self.completed_at = timezone.now()
        elif self.status != 'completed' and self.completed_at is not None:
            self.completed_at = None
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'status' in update_fields and 'completed_at' not in update_fields:
            kwargs['update_fields'] = list(update_fields) + ['completed_at']
        super().save(*args, **kwargs)

    def clean(self):
        if self.parent_task_id:
            if self.parent_task_id == self.pk:
                raise ValidationError({'parent_task': 'Une tâche ne peut pas être sa propre sous-tâche.'})
            if self.project_id and self.parent_task.project_id != self.project_id:
                raise ValidationError({'parent_task': 'La tâche parent doit appartenir au même projet.'})
        if self.estimated_hours is not None and self.estimated_hours < 0:
            raise ValidationError({'estimated_hours': 'Le nombre d’heures doit être positif.'})


class TaskLabel(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='task_labels')
    name = models.CharField(max_length=40)
    color = models.CharField(max_length=7, default='#64748b')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['project', 'name'], name='unique_task_label_per_project')]
        ordering = ['name']

    def __str__(self):
        return self.name


class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='task_comments')
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    body = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at']


class TaskAttachment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='attachments')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    file = models.FileField(upload_to='task_attachments/%Y/%m/', validators=[FileExtensionValidator(
        allowed_extensions=['pdf', 'doc', 'docx', 'txt', 'png', 'jpg', 'jpeg', 'csv', 'xlsx'])])
    original_name = models.CharField(max_length=255)
    size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)


def shared_file_upload_path(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f'shared_files/{instance.created_at:%Y/%m}/' + uuid.uuid4().hex + extension if instance.created_at else f'shared_files/{timezone.now():%Y/%m}/' + uuid.uuid4().hex + extension


class SharedFile(models.Model):
    VISIBILITY_CHOICES = [
        ('private', 'Privé'), ('group', 'Membres du groupe'), ('project', 'Membres du projet'),
    ]
    ALLOWED_EXTENSIONS = ('pdf', 'doc', 'docx', 'xls', 'xlsx', 'csv', 'txt', 'png', 'jpg', 'jpeg', 'gif', 'webp')
    MAX_SIZE = 25 * 1024 * 1024

    group = models.ForeignKey(Group, on_delete=models.CASCADE, null=True, blank=True, related_name='shared_files')
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True, related_name='shared_files')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='shared_files')
    file = models.FileField(upload_to=shared_file_upload_path)
    original_name = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField()
    visibility = models.CharField(max_length=10, choices=VISIBILITY_CHOICES, default='group')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='deleted_shared_files')

    class Meta:
        ordering = ['-created_at']
        constraints = [models.CheckConstraint(
            condition=(Q(group__isnull=False, project__isnull=True) | Q(group__isnull=True, project__isnull=False)),
            name='shared_file_one_scope',
        )]

    def clean(self):
        super().clean()
        if (self.group_id is None) == (self.project_id is None):
            raise ValidationError('Associez le fichier à un seul groupe ou projet.')
        if self.project_id and self.group_id and self.project.group_id != self.group_id:
            raise ValidationError({'project': 'Le projet doit appartenir au groupe associé.'})
        extension = os.path.splitext(self.original_name or self.file.name)[1].lower().lstrip('.')
        if extension not in self.ALLOWED_EXTENSIONS:
            raise ValidationError({'file': 'Ce type de fichier n’est pas autorisé.'})
        if self.size and self.size > self.MAX_SIZE:
            raise ValidationError({'file': 'La taille maximale est de 25 Mo.'})

    @property
    def scope_group(self):
        return self.group if self.group_id else self.project.group

    @property
    def file_type(self):
        return os.path.splitext(self.original_name)[1].lstrip('.').upper() or 'FICHIER'


class TaskActivity(models.Model):
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, related_name='activity')
    task_title = models.CharField(max_length=150)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=40)
    description = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class TaskAssignmentEvent(models.Model):
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, related_name='assignment_history')
    task_title = models.CharField(max_length=150)
    member_name = models.CharField(max_length=150)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=12, choices=[('assigned', 'Affecté'), ('unassigned', 'Retiré')])
    created_at = models.DateTimeField(auto_now_add=True)


class TaskReminder(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='reminders')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    deadline = models.DateField()
    reminder_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    viewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['task', 'recipient', 'deadline', 'reminder_date'], name='unique_task_reminder')]


class Notification(models.Model):
    CATEGORY_CHOICES = [
        ('task', 'Tâches'), ('group', 'Groupes'), ('meeting', 'Réunions'),
        ('contract', 'Contrats'), ('decision', 'Décisions'), ('mention', 'Mentions'),
    ]
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='collab_notifications')
    title = models.CharField(max_length=180)
    description = models.CharField(max_length=500, blank=True)
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES)
    content_type = models.ForeignKey(ContentType, null=True, blank=True, on_delete=models.SET_NULL)
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    related_object = GenericForeignKey('content_type', 'object_id')
    related_url = models.CharField(max_length=300, blank=True)
    event_key = models.CharField(max_length=180)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['recipient', 'event_key'], name='unique_notification_event_per_user')]

    @property
    def is_read(self):
        return self.read_at is not None
    
class TaskAssignment(models.Model):

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name='assignments'
    )

    project_member = models.ForeignKey(
        ProjectMember,
        on_delete=models.CASCADE,
        related_name='task_assignments'
    )

    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['task', 'project_member'],
                name='unique_task_assignment'
            )
        ]
        verbose_name = "Attribution de tâche"
        verbose_name_plural = "Attributions de tâche"
        ordering = ['task__deadline']

    def __str__(self):
        return f"{self.project_member.group_member.user} - {self.task.title}"

class Meeting(models.Model):

    STATUS_CHOICES = [
        ('scheduled', 'Planifiée'),
        ('completed', 'Terminée'),
        ('cancelled', 'Annulée'),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='meetings'
    )

    group = models.ForeignKey(Group, on_delete=models.CASCADE, null=True, blank=True, related_name='meetings')

    title = models.CharField(max_length=150)

    description = models.TextField(blank=True)

    agenda = models.TextField(blank=True)

    date = models.DateField()

    start_time = models.TimeField()

    end_time = models.TimeField()

    location = models.CharField(
        max_length=200,
        blank=True
    )

    meeting_link = models.URLField(
        blank=True
    )

    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='scheduled'
    )

    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='organized_meetings'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(
            condition=(Q(project__isnull=False, group__isnull=True) | Q(project__isnull=True, group__isnull=False)),
            name='meeting_one_scope',
        )]
        verbose_name = "Réunion de projet"
        verbose_name_plural = "Réunions de projet"
        ordering = ['-date', '-start_time']
    def __str__(self):
        return self.title

    @property
    def related_group(self):
        return self.group if self.group_id else (self.project.group if self.project_id else None)

class MeetingAttendance(models.Model):

    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('accepted', 'Acceptée'),
        ('declined', 'Déclinée'),
    ]

    meeting = models.ForeignKey(
        Meeting,
        on_delete=models.CASCADE,
        related_name='attendances'
    )

    group_member = models.ForeignKey(
        GroupMember,
        on_delete=models.CASCADE,
        related_name='meeting_attendances'
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='pending'
    )

    responded_at = models.DateTimeField(
        null=True,
        blank=True
    )

    # Présence réelle, notée par l'organisateur ou le responsable après la réunion
    # (la réponse à l'invitation ci-dessus n'est qu'une intention).
    PRESENCE_CHOICES = [
        ('present', 'Présent'),
        ('late', 'En retard'),
        ('absent', 'Absent'),
    ]
    presence = models.CharField('Présence réelle', max_length=10, choices=PRESENCE_CHOICES, blank=True)
    presence_recorded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['meeting', 'group_member'],
                name='unique_meeting_attendance'
            )
        ]
        verbose_name = "Participation à une réunion"
        verbose_name_plural = "Participations aux réunions"
        ordering = ['meeting__date', 'meeting__start_time']

    def __str__(self):
        return f"{self.group_member.user} - {self.meeting.title}"

class MeetingMinutes(models.Model):

    meeting = models.OneToOneField(
        Meeting,
        on_delete=models.CASCADE,
        related_name='minutes'
    )

    discussion_summary = models.TextField()

    decisions = models.TextField(blank=True)

    action_items = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_meeting_minutes'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name = "Compte rendu de réunion"
        verbose_name_plural = "Comptes rendus de réunion"
        ordering = ['-created_at']
    
    def __str__(self):
        return f"Minutes - {self.meeting.title}"

class Decision(models.Model):

    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('in_progress', 'En cours'),
        ('completed', 'Terminée'),
    ]

    meeting = models.ForeignKey(
        Meeting,
        on_delete=models.CASCADE,
        related_name='decisions_list'
    )

    converted_task = models.OneToOneField(Task, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='converted_decision')

    title = models.CharField(max_length=150)

    description = models.TextField(blank=True)

    responsible_member = models.ForeignKey(
        GroupMember,
        on_delete=models.SET_NULL,
        null=True,
        related_name='responsible_decisions'
    )

    deadline = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='pending'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_decisions'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name = "Décision de réunion"
        verbose_name_plural = "Décisions de réunion"
        ordering = ['deadline', '-created_at']

    def __str__(self):
        return self.title

class ContributionEvaluation(models.Model):
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='evaluations'
    )

    project_member = models.ForeignKey(
        ProjectMember,
        on_delete=models.CASCADE,
        related_name='evaluations'
    )

    evaluated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='given_evaluations'
    )

    # Legacy administrator-entered metrics remain nullable so existing records are preserved.
    task_completion_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(5)])
    work_quality_score = models.PositiveSmallIntegerField(validators=[MinValueValidator(0), MaxValueValidator(5)])
    collaboration_score = models.PositiveSmallIntegerField(validators=[MinValueValidator(0), MaxValueValidator(5)])
    deadline_respect_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(5)])
    communication_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(5)])
    reliability_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(5)])
    participation_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(5)])

    feedback = models.TextField(blank=True)
    # Le nom de l'évaluateur est masqué aux autres membres (y compris au responsable).
    is_anonymous = models.BooleanField('Évaluation anonyme', default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['project', 'project_member', 'evaluated_by'],
                name='unique_evaluator_member_evaluation'
            )
        ]
        verbose_name = "Évaluation de contribution"
        verbose_name_plural = "Évaluations de contribution"
        ordering = ['-created_at']

    def __str__(self):
        return (
            f"Evaluation of {self.project_member.group_member.user} "
            f"- {self.project.title}"
        )

    @property
    def overall_score(self):
        if self.participation_score is not None:
            return round((self.collaboration_score + self.communication_score + self.reliability_score
                + self.participation_score + self.work_quality_score) / 5, 2)
        return round(
            (
                self.task_completion_score
                + self.work_quality_score
                + self.collaboration_score
                + self.deadline_respect_score
            ) / 4,
            2
        )

    @property
    def is_peer_evaluation(self):
        return self.participation_score is not None

    @property
    def is_self_assessment(self):
        return self.evaluated_by_id is not None and self.evaluated_by_id == self.project_member.group_member.user_id


# ─── Objectifs mesurables, réactions supplémentaires ─────────────


class ProjectObjective(models.Model):
    """Objectif mesurable d'un projet : valeur cible, valeur atteinte, unité."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='objectives')
    title = models.CharField('Objectif', max_length=200)
    unit = models.CharField('Unité', max_length=40, blank=True)
    target_value = models.DecimalField('Valeur cible', max_digits=10, decimal_places=2,
        validators=[MinValueValidator(0.01)])
    current_value = models.DecimalField('Valeur atteinte', max_digits=10, decimal_places=2, default=0,
        validators=[MinValueValidator(0)])
    due_date = models.DateField('Échéance', null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['due_date', 'pk']
        verbose_name = 'Objectif du projet'
        verbose_name_plural = 'Objectifs du projet'

    def __str__(self):
        return self.title

    @property
    def progress(self):
        if not self.target_value:
            return 0
        return min(100, round(float(self.current_value) / float(self.target_value) * 100))

    @property
    def achieved(self):
        return self.current_value >= self.target_value

    @property
    def overdue(self):
        return bool(self.due_date and not self.achieved and self.due_date < timezone.localdate())


class TaskCommentReaction(models.Model):
    comment = models.ForeignKey(TaskComment, on_delete=models.CASCADE, related_name='reactions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    reaction = models.CharField(max_length=8, choices=DiscussionReaction.REACTION_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['comment', 'user', 'reaction'], name='unique_task_comment_reaction')]


class DirectMessageReaction(models.Model):
    message = models.ForeignKey(DirectMessage, on_delete=models.CASCADE, related_name='reactions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    reaction = models.CharField(max_length=8, choices=DiscussionReaction.REACTION_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['message', 'user', 'reaction'], name='unique_direct_message_reaction')]
