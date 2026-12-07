
from django.contrib import admin

from .models import (
    AuditLog,
    Group,
    GroupMember,
    GroupInvitation,
    GroupJoinRequest,
    GroupActivity,
    TeamContract,
    ContractAcceptance,
    Project,
    ProjectRole,
    ProjectMember,
    Task,
    TaskAssignment,
    Meeting,
    MeetingAttendance,
    MeetingMinutes,
    Decision,
    Notification,
    SharedFile,
    ContributionEvaluation,
)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'entity_label', 'actor', 'group', 'project', 'created_at')
    list_filter = ('action', 'created_at')
    search_fields = ('summary', 'entity_label', 'actor__username', 'group__name', 'project__title')
    list_select_related = ('actor', 'group', 'project', 'entity_type')
    readonly_fields = (
        'actor', 'action', 'entity_type', 'object_id', 'entity_label', 'summary',
        'previous_value', 'new_value', 'group', 'project', 'created_at',
    )
    ordering = ('-created_at',)

    def has_add_permission(self, request):
        return False

    def has_view_permission(self, request, obj=None):
        return True

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'recipient', 'category', 'created_at', 'read_at')
    list_filter = ('category', 'created_at', 'read_at')
    search_fields = ('title', 'description', 'recipient__username', 'event_key')


@admin.register(SharedFile)
class SharedFileAdmin(admin.ModelAdmin):
    list_display = ('original_name', 'owner', 'group', 'project', 'visibility', 'size', 'created_at', 'deleted_at')
    list_filter = ('visibility', 'created_at', 'deleted_at')
    search_fields = ('original_name', 'owner__username', 'group__name', 'project__title')


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):

    list_display = (
        'name',
        'created_by',
        'status',
        'max_members',
        'active_members',
        'created_at',
    )

    list_filter = (
        'status',
        'created_at',
    )

    search_fields = (
        'name',
        'description',
        'created_by__username',
    )

    readonly_fields = (
        'created_at',
    )

    ordering = ('-created_at',)

    @admin.display(description='Membres actifs')
    def active_members(self, obj):
        return f"{obj.get_active_members_count()} / {obj.max_members}"

@admin.register(GroupMember)
class GroupMemberAdmin(admin.ModelAdmin):

    list_display = (
        'user',
        'group',
        'role',
        'status',
        'joined_at',
    )

    list_filter = (
        'role',
        'status',
        'group',
    )

    search_fields = (
        'user__username',
        'group__name',
    )

    readonly_fields = (
        'joined_at',
    )

    list_select_related = (
        'user',
        'group',
    )

    ordering = ('group__name', 'role')

@admin.register(GroupInvitation)
class GroupInvitationAdmin(admin.ModelAdmin):

    list_display = (
        'group',
        'invited_user',
        'invited_by',
        'status',
        'created_at',
        'responded_at',
    )

    list_filter = (
        'status',
        'created_at',
    )

    search_fields = (
        'group__name',
        'invited_user__username',
        'invited_by__username',
    )

    readonly_fields = (
        'created_at',
        'responded_at',
        'expires_at',
    )


@admin.register(GroupJoinRequest)
class GroupJoinRequestAdmin(admin.ModelAdmin):
    list_display = ('group', 'user', 'status', 'created_at', 'responded_at', 'reviewed_by')
    list_filter = ('status', 'created_at')
    search_fields = ('group__name', 'user__username')
    readonly_fields = ('created_at', 'responded_at')


@admin.register(GroupActivity)
class GroupActivityAdmin(admin.ModelAdmin):
    list_display = ('group', 'event_type', 'actor', 'subject', 'created_at')
    list_filter = ('event_type', 'created_at')
    search_fields = ('group__name', 'description', 'actor__username', 'subject__username')
    readonly_fields = ('created_at',)

    list_select_related = (
        'group',
        'invited_user',
        'invited_by',
    )

    ordering = ('-created_at',)

@admin.register(TeamContract)
class TeamContractAdmin(admin.ModelAdmin):

    list_display = (
        'group',
        'created_at',
        'updated_at',
    )

    search_fields = (
        'group__name',
        'rules',
        'objectives',
    )

    readonly_fields = (
        'created_at',
        'updated_at',
    )

    list_select_related = ('group',)

    ordering = ('-created_at',)

    fieldsets = (
        ('Informations du groupe', {
            'fields': ('group',)
        }),
        ("Règles de l'équipe", {
            'fields': ('rules',)
        }),
        ('Objectifs du projet', {
            'fields': ('objectives',)
        }),
        ('Historique de la charte', {
            'fields': ('created_at', 'updated_at')
        }),
    )

@admin.register(ContractAcceptance)
class ContractAcceptanceAdmin(admin.ModelAdmin):

    list_display = (
        'member_name',
        'group_name',
        'accepted',
        'accepted_at',
    )

    list_filter = (
        'accepted',
        'contract__group',
    )

    search_fields = (
        'member__user__username',
        'contract__group__name',
    )

    readonly_fields = ('accepted_at',)

    list_select_related = (
        'member__user',
        'contract__group',
    )

    @admin.display(description='Membre')
    def member_name(self, obj):
        return obj.member.user

    @admin.display(description='Groupe')
    def group_name(self, obj):
        return obj.contract.group.name

@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):

    list_display = (
        'title',
        'group',
        'status',
        'start_date',
        'deadline',
        'project_progress',
    )

    list_filter = (
        'status',
        'start_date',
        'deadline',
    )

    search_fields = (
        'title',
        'description',
        'group__name',
    )

    readonly_fields = (
        'created_at',
        'updated_at',
        'project_progress',
    )

    list_select_related = ('group',)

    ordering = ('-created_at',)

    fieldsets = (
        ('Informations du projet', {
            'fields': ('title', 'description', 'group')
        }),
        ('Calendrier du projet', {
            'fields': ('start_date', 'deadline')
        }),
        ('Statut du projet', {
            'fields': ('status', 'project_progress')
        }),
        ('Historique', {
            'fields': ('created_at', 'updated_at')
        }),
    )

    @admin.display(description='Avancement')
    def project_progress(self, obj):
        from collaboration.services.project_progress_service import (
            calculate_project_progress
        )
        return f"{calculate_project_progress(obj)}%"

@admin.register(ProjectRole)
class ProjectRoleAdmin(admin.ModelAdmin):

    list_display = (
        'name',
        'project',
        'description_preview',
    )

    list_filter = (
        'project',
    )

    search_fields = (
        'name',
        'description',
        'project__title',
    )

    list_select_related = ('project',)

    ordering = ('project__title', 'name')

    @admin.display(description='Description')
    def description_preview(self, obj):
        if not obj.description:
            return "No description"
        return (
            obj.description[:60] + "..."
            if len(obj.description) > 60
            else obj.description
        )

@admin.register(ProjectMember)
class ProjectMemberAdmin(admin.ModelAdmin):

    list_display = (
        'member_name',
        'project',
        'role',
        'group_name',
        'assigned_at',
    )

    list_filter = (
        'project',
        'role',
        'group_member__group',
    )

    search_fields = (
        'group_member__user__username',
        'project__title',
        'role__name',
        'group_member__group__name',
    )

    readonly_fields = ('assigned_at',)

    list_select_related = (
        'project',
        'role',
        'group_member__user',
        'group_member__group',
    )

    ordering = ('project__title', 'role__name')

    @admin.display(description='Participant')
    def member_name(self, obj):
        return obj.group_member.user

    @admin.display(description='Groupe')
    def group_name(self, obj):
        return obj.group_member.group.name

@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):

    list_display = (
        'title',
        'project',
        'status',
        'priority',
        'start_date',
        'deadline',
        'estimated_hours',
        'created_by',
    )

    list_filter = (
        'status',
        'priority',
        'project',
        'deadline',
    )

    search_fields = (
        'title',
        'description',
        'project__title',
        'created_by__username',
    )

    readonly_fields = (
        'created_at',
        'updated_at',
    )

    list_select_related = (
        'project',
        'created_by',
    )

    ordering = ('deadline',)

    fieldsets = (
        ('Informations de la tâche', {
            'fields': ('title', 'description', 'project')
        }),
        ('Avancement de la tâche', {
            'fields': ('status', 'priority')
        }),
        ('Calendrier de la tâche', {
            'fields': (
                'start_date',
                'deadline',
                'estimated_hours',
            )
        }),
        ('Informations de création', {
            'fields': ('created_by', 'created_at', 'updated_at')
        }),
    )
@admin.register(TaskAssignment)
class TaskAssignmentAdmin(admin.ModelAdmin):

    list_display = (
        'task',
        'member_name',
        'project_name',
        'assigned_at',
    )

    list_filter = (
        'task__project',
        'assigned_at',
    )

    search_fields = (
        'task__title',
        'project_member__group_member__user__username',
        'task__project__title',
    )

    readonly_fields = ('assigned_at',)

    list_select_related = (
        'task__project',
        'project_member__group_member__user',
    )

    ordering = ('task__deadline',)

    @admin.display(description='Participant assigné')
    def member_name(self, obj):
        return obj.project_member.group_member.user

    @admin.display(description='Projet')
    def project_name(self, obj):
        return obj.task.project.title
@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):

    list_display = (
        'title',
        'project',
        'date',
        'start_time',
        'end_time',
        'organizer',
        'status',
    )

    list_filter = (
        'status',
        'date',
        'project',
    )

    search_fields = (
        'title',
        'description',
        'project__title',
        'organizer__username',
    )

    readonly_fields = ('created_at',)

    list_select_related = (
        'project',
        'organizer',
    )

    ordering = ('-date', '-start_time')

    fieldsets = (
        ('Informations de la réunion', {
            'fields': ('title', 'description', 'project')
        }),
        ('Horaire de la réunion', {
            'fields': ('date', 'start_time', 'end_time')
        }),
        ('Lieu de la réunion', {
            'fields': ('location', 'meeting_link')
        }),
        ('Organisation', {
            'fields': ('organizer', 'status')
        }),
        ('Historique', {
            'fields': ('created_at',)
        }),
    )
@admin.register(MeetingAttendance)
class MeetingAttendanceAdmin(admin.ModelAdmin):

    list_display = (
        'meeting',
        'member_name',
        'member_group',
        'status',
        'responded_at',
    )

    list_filter = (
        'status',
        'meeting__date',
        'meeting__project',
    )

    search_fields = (
        'meeting__title',
        'group_member__user__username',
        'group_member__group__name',
    )

    readonly_fields = ('responded_at',)

    list_select_related = (
        'meeting',
        'meeting__project',
        'group_member',
        'group_member__user',
        'group_member__group',
    )

    ordering = ('meeting__date', 'meeting__start_time')

    @admin.display(description='Membre')
    def member_name(self, obj):
        return obj.group_member.user

    @admin.display(description='Groupe')
    def member_group(self, obj):
        return obj.group_member.group.name

@admin.register(MeetingMinutes)
class MeetingMinutesAdmin(admin.ModelAdmin):

    list_display = (
        'meeting',
        'created_by',
        'created_at',
        'updated_at',
    )

    list_filter = (
        'created_at',
        'updated_at',
    )

    search_fields = (
        'meeting__title',
        'discussion_summary',
        'decisions',
        'action_items',
        'created_by__username',
    )

    readonly_fields = (
        'created_at',
        'updated_at',
    )

    list_select_related = (
        'meeting',
        'created_by',
    )

    ordering = ('-created_at',)

    fieldsets = (
        ('Informations de la réunion', {
            'fields': ('meeting', 'created_by')
        }),
        ('Résumé des échanges', {
            'fields': ('discussion_summary',)
        }),
        ('Décisions', {
            'fields': ('decisions',)
        }),
        ('Actions à suivre', {
            'fields': ('action_items',)
        }),
        ('Historique', {
            'fields': ('created_at', 'updated_at')
        }),
    )
@admin.register(Decision)
class DecisionAdmin(admin.ModelAdmin):

    list_display = (
        'title',
        'meeting',
        'responsible_member_name',
        'deadline',
        'status',
        'created_by',
    )

    list_filter = (
        'status',
        'deadline',
        'meeting',
    )

    search_fields = (
        'title',
        'description',
        'meeting__title',
        'responsible_member__user__username',
        'created_by__username',
    )

    readonly_fields = (
        'created_at',
        'updated_at',
    )

    list_select_related = (
        'meeting',
        'responsible_member__user',
        'created_by',
    )

    ordering = ('deadline', '-created_at')

    fieldsets = (
        ('Informations sur la décision', {
            'fields': ('meeting', 'title', 'description')
        }),
        ('Responsable', {
            'fields': ('responsible_member', 'deadline')
        }),
        ('Avancement', {
            'fields': ('status',)
        }),
        ('Informations de création', {
            'fields': ('created_by', 'created_at', 'updated_at')
        }),
    )

    @admin.display(description='Membre responsable')
    def responsible_member_name(self, obj):
        if obj.responsible_member:
            return obj.responsible_member.user
        return "Not assigned"
@admin.register(ContributionEvaluation)
class ContributionEvaluationAdmin(admin.ModelAdmin):

    list_display = (
        'member_name',
        'project',
        'evaluated_by',
        'task_completion_score',
        'work_quality_score',
        'collaboration_score',
        'deadline_respect_score',
        'overall_score_display',
        'created_at',
    )

    list_filter = (
        'project',
        'created_at',
    )

    search_fields = (
        'project__title',
        'project_member__group_member__user__username',
        'evaluated_by__username',
        'feedback',
    )

    readonly_fields = (
        'overall_score_display',
        'created_at',
        'updated_at',
    )

    list_select_related = (
        'project',
        'project_member__group_member__user',
        'evaluated_by',
    )

    ordering = ('-created_at',)

    fieldsets = (
        ("Informations sur l'évaluation", {
            'fields': ('project', 'project_member', 'evaluated_by')
        }),
        ('Notes de performance', {
            'fields': (
                'task_completion_score',
                'work_quality_score',
                'collaboration_score',
                'deadline_respect_score',
                'overall_score_display',
            )
        }),
        ('Commentaire', {
            'fields': ('feedback',)
        }),
        ('Historique', {
            'fields': ('created_at', 'updated_at')
        }),
    )

    @admin.display(description='Membre')
    def member_name(self, obj):
        return obj.project_member.group_member.user

    @admin.display(description='Note globale')
    def overall_score_display(self, obj):
        return f"{obj.overall_score}/5"


# Keep the admin landing page grouped by the workflows users manage.
_get_default_app_list = admin.site.get_app_list
_workflow_models = {
    "Gestion des groupes": {
        "Group", "GroupMember", "GroupInvitation", "GroupJoinRequest", "GroupActivity",
        "TeamContract", "ContractAcceptance",
    },
    "Gestion des projets et tâches": {
        "Project", "ProjectRole", "ProjectMember", "Task", "TaskAssignment",
    },
    "Organisation et suivi": {
        "Meeting", "MeetingAttendance", "MeetingMinutes", "Decision", "ContributionEvaluation", "AuditLog",
    },
}


def _get_workflow_app_list(request, app_label=None):
    app_list = _get_default_app_list(request, app_label)
    if app_label:
        return app_list

    collaboration_app = next(
        (app for app in app_list if app["app_label"] == "collaboration"), None
    )
    if collaboration_app is None:
        return app_list

    workflow_apps = []
    for title, model_names in _workflow_models.items():
        models = [model for model in collaboration_app["models"] if model["object_name"] in model_names]
        if models:
            workflow_apps.append({**collaboration_app, "name": title, "models": models})

    remaining = [app for app in app_list if app is not collaboration_app]
    return workflow_apps + remaining


admin.site.get_app_list = _get_workflow_app_list
