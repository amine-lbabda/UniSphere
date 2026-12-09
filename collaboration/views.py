from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Count, Exists, F, OuterRef, Q
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse, FileResponse, Http404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
import csv
import mimetypes
from datetime import timedelta
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView
from django.views.generic import DetailView
from django.utils import timezone
from django.utils.dateparse import parse_date

from .levels import can_see_group, same_level_users, scope_groups, student_level
from .forms import ContributionEvaluationForm, GroupForm, MeetingForm, ProjectForm, ProjectMilestoneForm, ProjectTemplateForm, SharedFileUploadForm, TaskForm, TeamContractForm
from .models import AuditLog, ContractAcceptance, ConversationParticipant, Decision, DirectConversation, DirectMessage, Discussion, DiscussionMention, DiscussionReaction, Group, GroupActivity, GroupInvitation, GroupJoinRequest, GroupMember, Meeting, MeetingAttendance, MeetingMinutes, Notification, Project, ProjectActivity, ProjectMilestone, ProjectMember, ProjectRole, ProjectTemplate, SharedFile, Task, TaskAssignment, TaskActivity, TaskAttachment, TaskComment, TaskLabel, TaskReminder, TaskAssignmentEvent, TeamContract
from .services.audit_service import record_audit_event
from .services.project_dashboard_service import get_project_dashboard
from .services.project_query_service import get_project_details
from .services.project_role_service import assign_project_role, create_project_role
from .models import ProjectRole
from .models import ContributionEvaluation, DirectMessageReaction, ProjectObjective, TaskCommentReaction
from decimal import Decimal
from .services.reaction_service import attach_reaction_summary, notify_task_comment_mentions, toggle_reaction
from .services.invitation_service import get_user_invitations, respond_to_invitation, send_invitation
from .services.member_service import change_member_role, remove_member
from .services.group_membership_service import archive_group, request_group_membership, restore_group, review_join_request
from .services.group_query_service import filter_groups
from .services.contract_service import accept_contract, create_contract, delete_contract, update_contract
from .services.task_assignment_service import assign_task, unassign_task
from .services.task_relation_service import add_task_dependency, replace_task_dependencies, set_task_parent
from .services.task_activity_service import record_task_activity
from .services.discussion_service import (can_access_scope, create_discussion, delete_discussion,
    edit_discussion, pin_discussion, toggle_discussion_reaction)
from .services.direct_message_service import (get_or_create_conversation, mark_conversation_read,
    send_direct_message, user_conversation)
from .services.meeting_attendance_service import initialize_meeting_attendance, record_meeting_presence, respond_to_meeting
from .services.meeting_service import invite_meeting_participant
from .services.notification_service import mark_all_notifications_read, mark_notification_read
from .services.shared_file_service import (accessible_group_ids, accessible_project_ids, can_manage_shared_file,
    can_view_shared_file, rename_shared_file, restore_shared_file, safe_display_name,
    soft_delete_shared_file, visible_shared_files)
from .services.meeting_minutes_service import create_meeting_minutes, delete_meeting_minutes, update_meeting_minutes
from .services.decision_service import convert_decision_to_task, create_decision, delete_decision, get_meeting_decisions, update_decision, update_decision_status
from .services.analytics_service import get_project_analytics, get_team_performance
from .services.contribution_service import evaluate_member, get_evaluation_summary


def _optional_posted_date(value):
    if not value:
        return None
    result = parse_date(value)
    if result is None:
        raise ValueError('La date saisie est invalide.')
    return result
from .services.group_delete_service import delete_group
from .services.group_service import create_group
from .services.group_update_service import update_group
from .services.meeting_service import create_meeting, record_meeting_activity, update_meeting
from .services.project_delete_service import delete_project
from .services.project_service import create_project
from .services.project_update_service import update_project
from .services.task_delete_service import delete_task
from .services.task_progress_service import update_task_status
from .services.task_service import create_task
from .services.task_update_service import update_task


class HomeView(View):
    def get(self, request):
        if request.user.is_authenticated:
            return redirect('courses:role_home')
        return render(request, 'collaboration/home.html')


class DashboardView(LoginRequiredMixin, View):
    """L'ancien tableau de bord de l'espace Collaboration est remplacé par la partie
    « Projets d'équipe » du tableau de bord global : on y redirige."""

    def get(self, request):
        return redirect('courses:role_home')


class ActivityFeedView(LoginRequiredMixin, View):
    FILTERS = [('group', 'Groupes'), ('project', 'Projets'), ('task', 'Tâches'),
               ('discussion', 'Discussions'), ('meeting', 'Réunions'), ('decision', 'Décisions'),
               ('audit', 'Journal d’audit')]

    def get(self, request):
        groups = Group.objects.filter(members__user=request.user, members__status='active').distinct()
        projects = Project.objects.filter(group__in=groups).distinct()
        entries = []
        for item in GroupActivity.objects.filter(group__in=groups).exclude(event_type='discussion_created').select_related('group', 'actor')[:200]:
            kind = 'meeting' if item.event_type.startswith('meeting_') else ('decision' if item.event_type.startswith('decision_') else 'group')
            entries.append({'kind': kind, 'label': item.get_event_type_display(), 'description': item.description,
                'actor': item.actor, 'created_at': item.created_at, 'url': reverse('collaboration:group-detail', args=[item.group_id])})
        for item in ProjectActivity.objects.filter(project__in=projects).exclude(event='discussion_created').select_related('project', 'actor')[:200]:
            kind = 'meeting' if item.event.startswith('meeting_') else ('decision' if item.event.startswith('decision_') else 'project')
            entries.append({'kind': kind, 'label': item.event.replace('_', ' ').capitalize(), 'description': item.description,
                'actor': item.actor, 'created_at': item.created_at, 'url': reverse('collaboration:project-detail', args=[item.project_id])})
        for item in AuditLog.objects.filter(
            Q(group__in=groups) | Q(project__in=projects)
        ).select_related('actor', 'group', 'project')[:300]:
            target = (
                reverse('collaboration:project-detail', args=[item.project_id]) if item.project_id
                else reverse('collaboration:group-detail', args=[item.group_id]) if item.group_id
                else None
            )
            entries.append({
                'kind': 'audit', 'label': item.action.replace('_', ' ').capitalize(),
                'description': item.summary, 'actor': item.actor,
                'created_at': item.created_at, 'url': target,
            })
        for item in TaskActivity.objects.filter(task__project__in=projects).select_related('task', 'actor')[:300]:
            entries.append({'kind': 'task', 'label': item.action.replace('_', ' ').capitalize(), 'description': item.description,
                'actor': item.actor, 'created_at': item.created_at,
                'url': reverse('collaboration:task-detail', args=[item.task_id]) if item.task_id else None})
        discussions = Discussion.objects.filter(Q(group__in=groups) | Q(project__in=projects)).select_related('author', 'group', 'project')[:300]
        for item in discussions:
            target = reverse('collaboration:group-discussions', args=[item.group_id]) if item.group_id else reverse('collaboration:project-discussions', args=[item.project_id])
            entries.append({'kind': 'discussion', 'label': 'Réponse' if item.parent_id else 'Discussion créée',
                'description': f'{item.author.get_username() if item.author else "Un membre"} : {item.body[:180]}',
                'actor': item.author, 'created_at': item.created_at, 'url': target})
        selected = request.GET.get('type', '')
        if selected in dict(self.FILTERS):
            entries = [entry for entry in entries if entry['kind'] == selected]
        entries.sort(key=lambda item: item['created_at'], reverse=True)
        return render(request, 'collaboration/activity_feed.html', {
            'entries': entries[:300], 'filters': self.FILTERS, 'selected_filter': selected,
        })


class GroupDiscussionView(LoginRequiredMixin, View):
    scope_key = 'group'

    def get_scope(self, pk):
        return get_object_or_404(Group, pk=pk)

    def get(self, request, pk):
        group = self.get_scope(pk)
        if not can_access_scope(request.user, group=group):
            raise Http404
        roots = Discussion.objects.filter(group=group, parent__isnull=True).select_related('author', 'pinned_by').prefetch_related('replies__author', 'reactions__user', 'mention_records__user')
        return render(request, 'collaboration/discussions.html', {
            'scope': group, 'scope_type': 'group', 'discussions': roots,
            'members': GroupMember.objects.filter(group=group, status='active').select_related('user'),
            'can_pin': GroupMember.objects.filter(group=group, user=request.user, role='leader', status='active').exists(),
            'reaction_choices': DiscussionReaction.REACTION_CHOICES,
        })

    def post(self, request, pk):
        group = self.get_scope(pk)
        if group.status == 'archived' or group.archived_at:
            messages.error(request, 'Le groupe est archivé et ses discussions sont en lecture seule.')
        else:
            try:
                create_discussion(request.user, request.POST.get('body', ''), group=group)
                messages.success(request, 'Discussion publiée.')
            except ValueError as exc:
                messages.error(request, str(exc))
        return redirect('collaboration:group-discussions', pk=pk)


class ProjectDiscussionView(GroupDiscussionView):
    def get_scope(self, pk):
        return get_object_or_404(Project.objects.select_related('group'), pk=pk)

    def get(self, request, pk):
        project = self.get_scope(pk)
        if not can_access_scope(request.user, project=project):
            raise Http404
        roots = Discussion.objects.filter(project=project, parent__isnull=True).select_related('author', 'pinned_by').prefetch_related('replies__author', 'reactions__user', 'mention_records__user')
        return render(request, 'collaboration/discussions.html', {
            'scope': project, 'scope_type': 'project', 'discussions': roots,
            'members': GroupMember.objects.filter(group=project.group, status='active').filter(Q(role='leader') | Q(project_assignments__project=project)).distinct().select_related('user'),
            'can_pin': GroupMember.objects.filter(group=project.group, user=request.user, role='leader', status='active').exists(),
            'reaction_choices': DiscussionReaction.REACTION_CHOICES,
        })

    def post(self, request, pk):
        project = self.get_scope(pk)
        if project.archived_at:
            messages.error(request, 'Le projet est archivé et ses discussions sont en lecture seule.')
        else:
            try:
                create_discussion(request.user, request.POST.get('body', ''), project=project)
                messages.success(request, 'Discussion publiée.')
            except ValueError as exc:
                messages.error(request, str(exc))
        return redirect('collaboration:project-discussions', pk=pk)


class DiscussionActionView(LoginRequiredMixin, View):
    def post(self, request, pk, action):
        discussion = get_object_or_404(Discussion.objects.select_related('group', 'project__group'), pk=pk)
        if not can_access_scope(request.user, group=discussion.group, project=discussion.project):
            raise Http404
        group = discussion.project.group if discussion.project else discussion.group
        if group.archived_at or group.status == 'archived' or (discussion.project and discussion.project.archived_at):
            messages.error(request, 'Cet espace est archivé et ses discussions sont en lecture seule.')
        else:
            try:
                if action == 'reply':
                    create_discussion(request.user, request.POST.get('body', ''), parent=discussion)
                    messages.success(request, 'Réponse publiée.')
                elif action == 'edit':
                    edit_discussion(request.user, discussion, request.POST.get('body', ''))
                    messages.success(request, 'Message modifié.')
                elif action == 'delete':
                    delete_discussion(request.user, discussion)
                    messages.success(request, 'Message supprimé.')
                elif action == 'pin':
                    pin_discussion(request.user, discussion, not discussion.is_pinned)
                    messages.success(request, 'Discussion épinglée.' if discussion.is_pinned else 'Discussion désépinglée.')
                elif action == 'unpin':
                    pin_discussion(request.user, discussion, not discussion.is_pinned)
                    messages.success(request, 'Discussion épinglée.' if discussion.is_pinned else 'Discussion désépinglée.')
                elif action == 'react':
                    added = toggle_discussion_reaction(request.user, discussion, request.POST.get('reaction'))
                    messages.success(request, 'Réaction ajoutée.' if added else 'Réaction retirée.')
                else:
                    raise ValueError('Action non disponible.')
            except ValueError as exc:
                messages.error(request, str(exc))
        if discussion.group_id:
            return redirect('collaboration:group-discussions', pk=discussion.group_id)
        return redirect('collaboration:project-discussions', pk=discussion.project_id)


class DirectMessageInboxView(LoginRequiredMixin, View):
    def get(self, request):
        memberships = ConversationParticipant.objects.filter(user=request.user).select_related('conversation')
        rows = []
        for membership in memberships:
            conversation = membership.conversation
            other = conversation.memberships.exclude(user=request.user).select_related('user').first()
            latest = conversation.messages.select_related('sender').order_by('-created_at').first()
            unread = conversation.messages.filter(sender__isnull=False).exclude(sender=request.user)
            if membership.last_read_at:
                unread = unread.filter(created_at__gt=membership.last_read_at)
            rows.append({'conversation': conversation, 'other': other.user if other else None,
                'latest': latest, 'unread': unread.count()})
        rows.sort(key=lambda row: row['latest'].created_at if row['latest'] else row['conversation'].updated_at, reverse=True)
        shared_group_ids = GroupMember.objects.filter(user=request.user, status='active', group__archived_at__isnull=True).values_list('group_id', flat=True)
        partners = get_user_model().objects.filter(group_memberships__group_id__in=shared_group_ids,
            group_memberships__status='active', is_active=True).exclude(pk=request.user.pk).distinct().order_by('username')
        return render(request, 'collaboration/messages/inbox.html', {'conversations': rows, 'partners': partners})

    def post(self, request):
        other = get_object_or_404(get_user_model(), pk=request.POST.get('recipient'), is_active=True)
        try:
            conversation = get_or_create_conversation(request.user, other)
            body = request.POST.get('body', '').strip()
            if body:
                send_direct_message(request.user, conversation, body)
            return redirect('collaboration:conversation-detail', pk=conversation.pk)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect('collaboration:message-inbox')


class DirectConversationView(LoginRequiredMixin, View):
    def get(self, request, pk):
        conversation = user_conversation(request.user, pk)
        if not conversation:
            raise Http404
        mark_conversation_read(request.user, conversation)
        partner = conversation.memberships.exclude(user=request.user).select_related('user').first()
        messages_qs = attach_reaction_summary(
            list(conversation.messages.select_related('sender').prefetch_related('reactions')), request.user)
        return render(request, 'collaboration/messages/conversation.html', {
            'conversation': conversation, 'partner': partner.user if partner else None,
            'direct_messages': messages_qs,
        })

    def post(self, request, pk):
        conversation = user_conversation(request.user, pk)
        if not conversation:
            raise Http404
        if request.POST.get('action') == 'react':
            message = get_object_or_404(DirectMessage, pk=request.POST.get('message'), conversation=conversation)
            try:
                toggle_reaction(DirectMessageReaction, 'message', message, request.user, request.POST.get('reaction'))
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect(reverse('collaboration:conversation-detail', args=[pk]) + f'#message-{message.pk}')
        try:
            send_direct_message(request.user, conversation, request.POST.get('body', ''))
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:conversation-detail', pk=pk)


class SignUpView(View):
    def get(self, request):
        return render(request, 'registration/signup.html', {'form': UserCreationForm()})

    def post(self, request):
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('collaboration:group-list')
        return render(request, 'registration/signup.html', {'form': form})


class StyledLoginView(LoginView):
    template_name = 'registration/login.html'
    redirect_authenticated_user = True


class PageContextMixin:
    section_name = ''
    page_title = ''
    page_description = ''
    submit_label = 'Save'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'section_name': self.section_name,
            'page_title': self.page_title,
            'page_description': self.page_description,
            'submit_label': self.submit_label,
        })
        return context


class ActiveMemberQuerysetMixin(LoginRequiredMixin):
    def member_groups(self):
        return Group.objects.filter(members__user=self.request.user, members__status='active')


class GroupListView(ActiveMemberQuerysetMixin, ListView):
    model = Group
    template_name = 'collaboration/groups/list.html'

    def get_queryset(self):
        return self.member_groups().distinct().prefetch_related('members').annotate(
            current_user_is_leader=Exists(GroupMember.objects.filter(
                group_id=OuterRef('pk'), user=self.request.user,
                status='active', role='leader',
            ))
        )


class GroupDiscoveryView(LoginRequiredMixin, ListView):
    model = Group
    template_name = 'collaboration/groups/discover.html'
    context_object_name = 'groups'
    paginate_by = 12

    def get_queryset(self):
        params = self.request.GET
        status = params.get('status')
        valid_statuses = {value for value, _ in Group.STATUS_CHOICES if value != 'archived'}
        if status not in valid_statuses:
            status = None
        capacity = params.get('capacity')
        if capacity not in ('available', 'full'):
            capacity = None
        project = params.get('project')
        if project not in ('with', 'without'):
            project = None
        groups = filter_groups(
            status=status,
            capacity=capacity,
            project=project,
        )
        groups = scope_groups(groups, self.request.user)
        if status is None:
            groups = groups.filter(status__in=('open', 'full'))
        keyword = params.get('q', '').strip()
        if keyword:
            groups = groups.filter(Q(name__icontains=keyword) | Q(description__icontains=keyword))
        groups = groups.annotate(places_available=F('max_members') - F('active_member_count'))
        ordering = params.get('sort', 'newest')
        sort_map = {
            'newest': ('-created_at',),
            'name': ('name',),
            'available': ('-places_available', 'name'),
            'members': ('-active_member_count', 'name'),
        }
        return groups.order_by(*sort_map.get(ordering, sort_map['newest']))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'filters': self.request.GET,
            'viewer_level': student_level(self.request.user),
            'status_choices': [(value, label) for value, label in Group.STATUS_CHOICES if value != 'archived'],
            'sort_choices': [('newest', 'Plus récents'), ('name', 'Nom'), ('available', 'Places disponibles'), ('members', 'Taille du groupe')],
        })
        return context


class GroupDetailView(LoginRequiredMixin, DetailView):
    model = Group
    template_name = 'collaboration/groups/detail.html'

    def get_queryset(self):
        return Group.objects.annotate(
            active_member_count=Count('members', filter=Q(members__status='active'))
        ).prefetch_related('members__user', 'invitations__invited_user')

    def get_object(self, queryset=None):
        group = super().get_object(queryset)
        is_member = GroupMember.objects.filter(group=group, user=self.request.user, status='active').exists()
        if ((group.status == 'archived' or group.archived_at) and not is_member) or not can_see_group(group, self.request.user):
            from django.http import Http404
            raise Http404
        return group

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_member'] = GroupMember.objects.filter(
            group=self.object, user=self.request.user, status='active'
        ).exists()
        context['is_leader'] = GroupMember.objects.filter(
            group=self.object, user=self.request.user, role='leader', status='active'
        ).exists()
        context['group_leader'] = self.object.members.filter(
            status='active', role='leader'
        ).select_related('user').first()
        context['active_member_count'] = self.object.active_member_count
        context['available_places'] = max(self.object.max_members - self.object.active_member_count, 0)
        context['pending_join_request'] = GroupJoinRequest.objects.filter(
            group=self.object, user=self.request.user, status='pending'
        ).first()
        context['join_requests'] = GroupJoinRequest.objects.filter(
            group=self.object, status='pending'
        ).select_related('user') if context['is_leader'] else GroupJoinRequest.objects.none()
        context['own_join_request_history'] = GroupJoinRequest.objects.filter(
            group=self.object, user=self.request.user
        ).order_by('-created_at')[:10]
        context['group_activity'] = GroupActivity.objects.filter(
            group=self.object
        ).select_related('actor', 'subject')[:20] if context['is_member'] else GroupActivity.objects.none()
        context['invite_candidates'] = same_level_users(self.object, get_user_model().objects.exclude(
            pk__in=self.object.members.values_list('user_id', flat=True)
        ).filter(is_active=True)).order_by('username') if context['is_leader'] else get_user_model().objects.none()
        context['group_invitations'] = self.object.invitations.select_related(
            'invited_user', 'invited_by'
        ) if context['is_leader'] else GroupInvitation.objects.none()
        context['contract'] = TeamContract.objects.filter(group=self.object).first() if context['is_member'] else None
        if context['contract']:
            context['acceptances'] = ContractAcceptance.objects.filter(
                contract=context['contract']
            ).select_related('member__user')
            context['has_accepted_contract'] = ContractAcceptance.objects.filter(
                contract=context['contract'], member__user=self.request.user, accepted=True
            ).exists()
        context['can_request_membership'] = (
            not context['is_member'] and not context['pending_join_request']
            and context['available_places'] > 0
            and self.object.status not in ('closed', 'archived')
            and not self.object.archived_at
        )
        return context


class GroupJoinRequestView(LoginRequiredMixin, View):
    def post(self, request, pk):
        group = get_object_or_404(Group, pk=pk)
        try:
            request_group_membership(group, request.user, request.POST.get('message', ''))
            messages.success(request, 'Votre demande d’adhésion a été envoyée au leader.')
        except ValueError as exc:
            messages.error(request, str(exc))
            if not can_see_group(group, request.user):
                return redirect('collaboration:group-discover')
        return redirect('collaboration:group-detail', pk=pk)


class MyGroupJoinRequestsView(LoginRequiredMixin, ListView):
    model = GroupJoinRequest
    template_name = 'collaboration/groups/my_requests.html'
    context_object_name = 'join_requests'
    paginate_by = 20

    def get_queryset(self):
        return GroupJoinRequest.objects.filter(user=self.request.user).select_related(
            'group', 'reviewed_by'
        ).order_by('-created_at')


class GroupRequestsQueueView(LoginRequiredMixin, ListView):
    model = GroupJoinRequest
    template_name = 'collaboration/groups/review_requests.html'
    context_object_name = 'join_requests'
    paginate_by = 20

    def get_queryset(self):
        return GroupJoinRequest.objects.filter(
            group__members__user=self.request.user,
            group__members__role='leader',
            group__members__status='active',
            status='pending',
        ).select_related('group', 'user').distinct().order_by('-created_at')


class GroupRequestsQueueView(LoginRequiredMixin, ListView):
    model = GroupJoinRequest
    template_name = 'collaboration/groups/review_requests.html'
    context_object_name = 'join_requests'
    paginate_by = 20

    def get_queryset(self):
        return GroupJoinRequest.objects.filter(
            group__members__user=self.request.user,
            group__members__role='leader',
            group__members__status='active',
            status='pending',
        ).select_related('group', 'user').distinct().order_by('-created_at')


class GroupJoinRequestReviewView(LoginRequiredMixin, View):
    def post(self, request, pk, request_pk, decision):
        group = get_object_or_404(Group, pk=pk)
        join_request = get_object_or_404(GroupJoinRequest, pk=request_pk, group=group)
        try:
            review_join_request(join_request, request.user, decision)
            messages.success(request, 'La demande a été traitée.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:group-detail', pk=pk)


class GroupArchiveView(LoginRequiredMixin, View):
    def post(self, request, pk, action):
        group = get_object_or_404(Group, pk=pk)
        try:
            if action == 'archive':
                archive_group(group, request.user)
                messages.success(request, 'Le groupe a été archivé. Son historique est conservé.')
            elif action == 'restore':
                restore_group(group, request.user)
                messages.success(request, 'Le groupe a été restauré.')
            else:
                raise ValueError('Cette action n’est pas disponible.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:group-detail', pk=pk)


class GroupInviteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        group = get_object_or_404(Group, pk=pk)
        try:
            invited_user = get_user_model().objects.get(pk=request.POST.get('invited_user'))
            send_invitation(group, invited_user, request.user)
            messages.success(request, 'L’invitation a été envoyée.')
        except (ValueError, get_user_model().DoesNotExist) as exc:
            messages.error(request, str(exc) or 'Veuillez sélectionner un utilisateur valide.')
        return redirect('collaboration:group-detail', pk=pk)


class GroupMemberActionView(LoginRequiredMixin, View):
    def post(self, request, pk, member_pk, action):
        group = get_object_or_404(Group, pk=pk)
        membership = get_object_or_404(GroupMember.objects.select_related('user'), pk=member_pk, group=group)
        try:
            if action == 'remove':
                remove_member(group, membership.user, request.user)
                messages.success(request, 'Le membre a été retiré du groupe.')
            elif action == 'leader':
                change_member_role(group, membership.user, request.user, 'leader')
                messages.success(request, 'Le rôle de leader a été transféré.')
            else:
                messages.error(request, 'Cette action n’est pas disponible.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:group-detail', pk=pk)


class TeamContractView(LoginRequiredMixin, View):
    def post(self, request, pk):
        group = get_object_or_404(Group, pk=pk)
        contract = TeamContract.objects.filter(group=group).first()
        if request.POST.get('action') == 'accept' and contract:
            try:
                accept_contract(contract, request.user)
                messages.success(request, 'Votre acceptation du contrat a été enregistrée.')
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect('collaboration:group-detail', pk=pk)
        if request.POST.get('action') == 'delete' and contract:
            try:
                delete_contract(contract, request.user)
                messages.success(request, 'Le contrat et ses acceptations ont été supprimés.')
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect('collaboration:group-detail', pk=pk)
        form = TeamContractForm(request.POST, instance=contract)
        if form.is_valid():
            try:
                if contract:
                    update_contract(contract, request.user, form.cleaned_data['rules'], form.cleaned_data['objectives'])
                    messages.success(request, 'Le contrat d’équipe a été mis à jour.')
                else:
                    create_contract(group, request.user, form.cleaned_data['rules'], form.cleaned_data['objectives'])
                    messages.success(request, 'Le contrat d’équipe a été créé.')
            except ValueError as exc:
                messages.error(request, str(exc))
        else:
            for error in form.non_field_errors():
                messages.error(request, error)
            for field in form:
                for error in field.errors:
                    messages.error(request, f'{field.label} : {error}')
        return redirect('collaboration:group-detail', pk=pk)


class InvitationListView(LoginRequiredMixin, View):
    def get(self, request):
        return render(request, 'collaboration/invitations/list.html', {
            'invitations': get_user_invitations(request.user),
            'now': timezone.now(),
        })


class InvitationRespondView(LoginRequiredMixin, View):
    def post(self, request, pk, response):
        invitation = get_object_or_404(GroupInvitation.objects.filter(invited_user=request.user), pk=pk)
        try:
            invitation = respond_to_invitation(invitation, request.user, response)
            if invitation.status == 'expired':
                messages.error(request, 'Cette invitation a expiré.')
            else:
                messages.success(request, 'Votre réponse à l’invitation a été enregistrée.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:invitation-list')


class GroupCreateView(LoginRequiredMixin, PageContextMixin, CreateView):
    model = Group
    form_class = GroupForm
    template_name = 'collaboration/groups/form.html'
    section_name = 'Groups'
    page_title = 'Créer un groupe'
    page_description = 'Créez un groupe pour réunir votre équipe autour d’un projet.'
    submit_label = 'Créer le groupe'

    @transaction.atomic
    def form_valid(self, form):
        self.object = create_group(
            name=form.cleaned_data['name'],
            description=form.cleaned_data['description'],
            creator=self.request.user,
            max_members=form.cleaned_data['max_members'],
        )
        messages.success(self.request, 'Votre groupe a été créé.')
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse_lazy('collaboration:group-list')


class GroupLeaderMixin(ActiveMemberQuerysetMixin):
    def get_queryset(self):
        return Group.objects.filter(members__user=self.request.user, members__status='active', members__role='leader').distinct()


class GroupUpdateView(GroupLeaderMixin, PageContextMixin, UpdateView):
    model = Group
    form_class = GroupForm
    template_name = 'collaboration/groups/form.html'
    section_name = 'Groups'
    page_title = 'Modifier le groupe'
    submit_label = 'Enregistrer les modifications'

    def form_valid(self, form):
        try:
            self.object = update_group(
                self.get_object(), self.request.user,
                name=form.cleaned_data['name'],
                description=form.cleaned_data['description'],
                max_members=form.cleaned_data['max_members'],
            )
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, 'Les informations du groupe ont été mises à jour.')
        return redirect('collaboration:group-list')


class GroupDeleteView(GroupLeaderMixin, DeleteView):
    model = Group
    template_name = 'collaboration/groups/confirm_delete.html'
    success_url = reverse_lazy('collaboration:group-list')

    def form_valid(self, form):
        try:
            delete_group(self.object, self.request.user)
        except ValueError as exc:
            messages.error(self.request, str(exc))
            return redirect('collaboration:group-list')
        messages.success(self.request, 'Le groupe a été supprimé.')
        return redirect(self.success_url)


class ProjectListView(ActiveMemberQuerysetMixin, ListView):
    model = Project
    template_name = 'collaboration/projects/list.html'

    def get_queryset(self):
        return Project.objects.filter(group__in=self.member_groups(), archived_at__isnull=True).select_related('group').distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['project_templates'] = ProjectTemplate.objects.all().order_by('name')
        # Fusées : avancement réel et jours restants pour chaque projet listé.
        from .services.project_progress_service import calculate_project_progress
        today = timezone.localdate()
        for project in context['object_list']:
            project.progress = round(calculate_project_progress(project))
            project.days_left = (project.deadline - today).days
        context['available_project_groups'] = Group.objects.filter(members__user=self.request.user, members__status='active', members__role='leader').exclude(project__isnull=False).distinct()
        return context


@login_required
def archived_project_list(request):
    projects = Project.objects.filter(
        group__members__user=request.user, group__members__status='active',
        group__members__role='leader', archived_at__isnull=False,
    ).select_related('group').distinct()
    return render(request, 'collaboration/projects/archived.html', {'projects': projects})


class ProjectDetailView(ActiveMemberQuerysetMixin, DetailView):
    model = Project
    template_name = 'collaboration/projects/detail.html'

    def get_queryset(self):
        return Project.objects.filter(group__in=self.member_groups()).select_related('group').distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(get_project_dashboard(self.object))
        context['project_details'] = get_project_details(self.object.pk)
        context['active_group_members'] = GroupMember.objects.filter(
            group=self.object.group, status='active'
        ).select_related('user')
        context['project_roles'] = self.object.roles.prefetch_related('assigned_members__group_member__user')
        context['is_project_leader'] = GroupMember.objects.filter(
            group=self.object.group, user=self.request.user,
            role='leader', status='active'
        ).exists()
        context['milestone_form'] = ProjectMilestoneForm(project=self.object)
        context['project_templates'] = ProjectTemplate.objects.filter(created_by=self.request.user)
        objectives = list(self.object.objectives.all())
        context['objectives'] = objectives
        context['objectives_achieved'] = sum(1 for objective in objectives if objective.achieved)
        context['can_update_objectives'] = context['is_project_leader'] or ProjectMember.objects.filter(
            project=self.object, group_member__user=self.request.user, group_member__status='active'
        ).exists()
        from collaboration.services.insights_service import workload_imbalance
        context['imbalance'] = workload_imbalance(self.object)
        context['duplicate_groups'] = Group.objects.filter(members__user=self.request.user, members__status='active', members__role='leader').exclude(project__isnull=False).distinct()
        return context


@login_required
def project_analytics(request, pk):
    project = get_object_or_404(
        Project.objects.filter(
            group__members__user=request.user, group__members__status='active'
        ).select_related('group').distinct(),
        pk=pk,
    )
    context = get_project_analytics(project)
    context.update({'project': project, 'page_title': 'Analytique du projet'})
    return render(request, 'collaboration/projects/analytics.html', context)


@login_required
def team_performance(request):
    groups = Group.objects.filter(
        members__user=request.user, members__status='active'
    ).distinct().order_by('name')
    projects = Project.objects.filter(
        group__in=groups, archived_at__isnull=True
    ).select_related('group').order_by('title')

    group_value = request.GET.get('group', '')
    selected_group = None
    if group_value:
        selected_group = get_object_or_404(groups, pk=group_value)
        projects = projects.filter(group=selected_group)

    project_choices = projects
    performance_projects = projects
    project_value = request.GET.get('project', '')
    selected_project = None
    if project_value:
        selected_project = get_object_or_404(project_choices, pk=project_value)
        if selected_group is None:
            selected_group = selected_project.group
            project_choices = Project.objects.filter(
                group=selected_group, archived_at__isnull=True
            ).order_by('title')
        performance_projects = Project.objects.filter(pk=selected_project.pk)
    elif selected_group:
        performance_projects = project_choices.filter(group=selected_group)

    start_value = request.GET.get('start_date', '')
    end_value = request.GET.get('end_date', '')
    start_date = parse_date(start_value) if start_value else None
    end_date = parse_date(end_value) if end_value else None
    if start_value and not start_date:
        messages.error(request, 'La date de début saisie est invalide.')
    if end_value and not end_date:
        messages.error(request, 'La date de fin saisie est invalide.')
    if start_date and end_date and start_date > end_date:
        messages.error(request, 'La date de début doit précéder la date de fin.')
        start_date = end_date = None

    performance = get_team_performance(
        performance_projects, start_date=start_date, end_date=end_date
    )
    member_rows = list(performance['members'])
    from collaboration.services.insights_service import member_insights, team_insights, workload_imbalance
    insights = member_insights(member_rows, start_date=start_date, end_date=end_date)
    for row in member_rows:
        row.insights = insights[row.pk]
    imbalances = [
        {'project': project, **result}
        for project in performance_projects
        for result in [workload_imbalance(project)] if result['alerts']
    ]
    return render(request, 'collaboration/analytics/team_performance.html', {
        **performance,
        'team': team_insights(performance_projects, insights, start_date=start_date, end_date=end_date),
        'imbalances': imbalances,
        'week_labels': [item['week'] for item in next(iter(insights.values()))['weekly']] if insights else [],
        'groups': groups,
        'projects': project_choices,
        'selected_group': selected_group,
        'selected_project': selected_project,
        'member_chart_labels': [
            f"{row.group_member.user.get_username()} · {row.project.title}"
            for row in member_rows
        ],
        'member_chart_values': [row.tasks_assigned for row in member_rows],
        'members': member_rows,
        'start_date': start_value if start_date else '',
        'end_date': end_value if end_date else '',
        'page_title': 'Performance de l’équipe',
    })


@login_required
def project_evaluations(request, pk):
    project = get_object_or_404(
        Project.objects.filter(
            group__members__user=request.user, group__members__status='active'
        ).select_related('group').distinct(),
        pk=pk,
    )
    evaluator = ProjectMember.objects.filter(
        project=project, group_member__user=request.user,
        group_member__status='active',
    ).first()
    is_leader = GroupMember.objects.filter(
        group=project.group, user=request.user, role='leader', status='active'
    ).exists()
    if evaluator is None and not is_leader:
        raise Http404

    participants = ProjectMember.objects.filter(
        project=project, group_member__status='active'
    ).select_related('group_member__user', 'role').order_by(
        'group_member__user__username'
    )
    # Les pairs et soi-même (auto-évaluation) ; une seule évaluation par membre et par évaluateur.
    already = ContributionEvaluation.objects.filter(project=project, evaluated_by=request.user).values('project_member_id')
    eligible_participants = participants.exclude(pk__in=already) if evaluator else participants.none()
    form = ContributionEvaluationForm(project_members=eligible_participants, current_user=request.user)
    if request.method == 'POST':
        if evaluator is None:
            raise Http404
        form = ContributionEvaluationForm(
            request.POST, project_members=participants, current_user=request.user
        )
        form._current_user_id = request.user.pk
        if form.is_valid():
            try:
                evaluate_member(
                    project,
                    form.cleaned_data['project_member'],
                    request.user,
                    collaboration_score=form.cleaned_data['collaboration_score'],
                    communication_score=form.cleaned_data['communication_score'],
                    reliability_score=form.cleaned_data['reliability_score'],
                    participation_score=form.cleaned_data['participation_score'],
                    work_quality_score=form.cleaned_data['work_quality_score'],
                    feedback=form.cleaned_data['feedback'],
                    is_anonymous=form.cleaned_data.get('is_anonymous', False),
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, 'Votre évaluation a été enregistrée.')
                return redirect('collaboration:project-evaluations', pk=project.pk)

    summary = get_evaluation_summary(project)
    return render(request, 'collaboration/projects/evaluations.html', {
        'project': project,
        'summary': summary,
        'form': form,
        'can_submit': evaluator is not None and eligible_participants.exists()
            and not project.archived_at,
        'page_title': 'Évaluation des contributions',
    })


def _project_leader(project, user):
    return GroupMember.objects.filter(group=project.group, user=user, role='leader', status='active').exists()


@login_required
def project_timeline(request, pk):
    project = get_object_or_404(Project.objects.filter(group__members__user=request.user, group__members__status='active').distinct(), pk=pk)
    anchor = parse_date(request.GET.get('date', '')) or timezone.localdate()
    period_start = anchor.replace(day=1)
    period_end = (period_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    entries = []
    for task in project.tasks.prefetch_related('depends_on'):
        prerequisites = list(task.depends_on.all())
        entries.append({'title': task.title, 'kind': 'Tâche', 'start': task.start_date or task.deadline, 'end': task.deadline, 'status': task.status, 'progress': 100 if task.status == 'completed' else (50 if task.status in ('in_progress', 'review') else 0),
            'url': reverse('collaboration:task-detail', args=[task.pk]),
            'depends_on': [item.title for item in prerequisites],
            'blocked': task.status != 'completed' and any(item.status != 'completed' for item in prerequisites)})
    for milestone in project.milestones.all():
        entries.append({'title': milestone.title, 'kind': 'Jalon', 'start': milestone.start_date, 'end': milestone.due_date, 'status': milestone.status, 'progress': 100 if milestone.status == 'completed' else 0})
    entries = [item for item in entries if item['start'] < period_end and item['end'] >= period_start]
    period_days = (period_end - period_start).days
    for item in entries:
        visible_start = max(item['start'], period_start)
        visible_end = min(item['end'] + timedelta(days=1), period_end)
        item['left'] = max(0, (visible_start-period_start).days / period_days * 100)
        item['width'] = max(2, (visible_end-visible_start).days / period_days * 100)
    entries.sort(key=lambda item: (item['start'], item['end'], item['title']))
    return render(request, 'collaboration/projects/timeline.html', {
        'project': project, 'entries': entries, 'period_start': period_start, 'period_end': period_end,
        'previous_period': period_start - timedelta(days=1), 'next_period': period_end,
    })


@login_required
def project_milestone_manage(request, pk, milestone_pk=None):
    project = get_object_or_404(Project, pk=pk)
    if request.method == 'GET':
        if not GroupMember.objects.filter(group=project.group, user=request.user, status='active').exists():
            return get_object_or_404(Project, pk=-1)
        milestone = get_object_or_404(ProjectMilestone, pk=milestone_pk, project=project) if milestone_pk else None
        return render(request, 'collaboration/projects/milestones.html', {
            'project': project,
            'milestones': project.milestones.all(),
            'form': ProjectMilestoneForm(instance=milestone, project=project),
            'editing': milestone,
            'can_manage': _project_leader(project, request.user) and not project.archived_at,
        })
    if request.method != 'POST':
        return HttpResponseNotAllowed(['GET', 'POST'])
    if not _project_leader(project, request.user) or project.archived_at:
        messages.error(request, 'Seul le responsable peut modifier les jalons d’un projet actif.')
        return redirect('collaboration:project-detail', pk=pk)
    milestone = get_object_or_404(ProjectMilestone, pk=milestone_pk, project=project) if milestone_pk else None
    action = request.POST.get('action', 'save')
    if action == 'delete' and milestone:
        ProjectActivity.objects.create(project=project, actor=request.user, event='milestone_deleted', description=f'Jalon supprimé : {milestone.title}')
        milestone.delete()
        messages.success(request, 'Jalon supprimé.')
    else:
        form = ProjectMilestoneForm(request.POST, instance=milestone, project=project)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.project = project
            obj.full_clean()
            obj.save()
            ProjectActivity.objects.create(project=project, actor=request.user, event='milestone_saved', description=f'Jalon mis à jour : {obj.title}')
            messages.success(request, 'Jalon enregistré.')
        else:
            for error in form.errors.values(): messages.error(request, error)
    return redirect('collaboration:project-detail', pk=pk)


@login_required
@require_POST
@transaction.atomic
def project_archive_action(request, pk, action):
    project = get_object_or_404(Project, pk=pk)
    if not _project_leader(project, request.user):
        messages.error(request, 'Seul le responsable du groupe peut archiver ou restaurer le projet.')
    elif action == 'archive' and not project.archived_at:
        previous_status = project.archived_at
        project.archived_at, project.archived_by = timezone.now(), request.user
        project.save(update_fields=['archived_at', 'archived_by', 'updated_at'])
        ProjectActivity.objects.create(project=project, actor=request.user, event='archived', description='Projet archivé.')
        record_audit_event(
            request.user, 'project_archived', project,
            f'{request.user.get_username()} a archivé le projet {project.title}.',
            previous_value={'archived': bool(previous_status)},
            new_value={'archived': True},
        )
        messages.success(request, 'Projet archivé.')
    elif action == 'restore' and project.archived_at:
        project.archived_at, project.archived_by = None, None
        project.save(update_fields=['archived_at', 'archived_by', 'updated_at'])
        ProjectActivity.objects.create(project=project, actor=request.user, event='restored', description='Projet restauré.')
        record_audit_event(
            request.user, 'project_restored', project,
            f'{request.user.get_username()} a restauré le projet {project.title}.',
            previous_value={'archived': True},
            new_value={'archived': False},
        )
        messages.success(request, 'Projet restauré.')
    return redirect('collaboration:project-detail', pk=pk)


@login_required
@require_POST
def project_template_create(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if not _project_leader(project, request.user) or project.archived_at:
        messages.error(request, 'Action réservée au responsable d’un projet actif.')
        return redirect('collaboration:project-detail', pk=pk)
    form = ProjectTemplateForm(request.POST)
    if form.is_valid():
        structure = {
            'tasks': [{'title': t.title, 'description': t.description, 'priority': t.priority,
                       'start_offset': (t.start_date-project.start_date).days if t.start_date else 0,
                       'duration': max(0, (t.deadline-(t.start_date or project.start_date)).days),
                       'estimated_hours': t.estimated_hours} for t in project.tasks.all()],
            'milestones': [{'title': m.title, 'description': m.description,
                            'start_offset': (m.start_date-project.start_date).days,
                            'duration': (m.due_date-m.start_date).days} for m in project.milestones.all()],
            'roles': list(project.roles.values('name', 'description')),
        }
        duration = max(1, (project.deadline - project.start_date).days)
        template = form.save(commit=False)
        template.duration_days, template.structure, template.created_by = duration, structure, request.user
        template.save()
        messages.success(request, 'Modèle de projet enregistré avec ses tâches, jalons et rôles.')
    return redirect('collaboration:project-detail', pk=pk)


@login_required
@require_POST
def project_create_from_template(request, template_pk):
    from django.db import transaction
    template = get_object_or_404(ProjectTemplate, pk=template_pk)
    group = get_object_or_404(Group, pk=request.POST.get('group'))
    if not GroupMember.objects.filter(group=group, user=request.user, role='leader', status='active').exists():
        messages.error(request, 'Seul le responsable du groupe peut créer un projet depuis un modèle.')
        return redirect('collaboration:project-list')
    if Project.objects.filter(group=group).exists():
        messages.error(request, 'Ce groupe possède déjà un projet.')
        return redirect('collaboration:project-list')
    start = parse_date(request.POST.get('start_date', '')) or timezone.localdate()
    with transaction.atomic():
        project = Project.objects.create(group=group, title=request.POST.get('title', '').strip() or template.name,
            description=template.description, start_date=start,
            deadline=start + timedelta(days=template.duration_days), status='planning')
        data = template.structure or {}
        for item in data.get('roles', []): ProjectRole.objects.create(project=project, **item)
        for item in data.get('tasks', []):
            task_start = start + timedelta(days=item.get('start_offset', 0))
            Task.objects.create(project=project, title=item['title'], description=item.get('description', ''),
                status='todo', priority=item.get('priority', 'medium'), start_date=task_start,
                deadline=task_start+timedelta(days=item.get('duration', 0)),
                estimated_hours=item.get('estimated_hours'), created_by=request.user)
        for item in data.get('milestones', []):
            milestone_start = start + timedelta(days=item.get('start_offset', 0))
            ProjectMilestone.objects.create(project=project, title=item['title'], description=item.get('description', ''),
                start_date=milestone_start, due_date=milestone_start+timedelta(days=item.get('duration', 0)))
        ProjectActivity.objects.create(project=project, actor=request.user, event='created_from_template', description=f'Projet créé à partir du modèle « {template.name} ».')
    messages.success(request, 'Projet créé depuis le modèle.')
    return redirect('collaboration:project-detail', pk=project.pk)


@login_required
@require_POST
def project_duplicate(request, pk):
    from django.db import transaction
    from datetime import date
    source = get_object_or_404(Project, pk=pk)
    target_group = get_object_or_404(Group, pk=request.POST.get('group'))
    if not _project_leader(source, request.user) or not GroupMember.objects.filter(group=target_group, user=request.user, role='leader', status='active').exists():
        messages.error(request, 'Vous devez diriger le projet source et le groupe de destination.')
        return redirect('collaboration:project-detail', pk=pk)
    if source.archived_at or Project.objects.filter(group=target_group).exists():
        messages.error(request, 'Le projet source doit être actif et le groupe de destination sans projet.')
        return redirect('collaboration:project-detail', pk=pk)
    start = parse_date(request.POST.get('start_date', '')) or timezone.localdate()
    deadline = start + timedelta(days=max(1, (source.deadline-source.start_date).days))
    with transaction.atomic():
        clone = Project.objects.create(group=target_group, title=request.POST.get('title', '').strip() or f'{source.title} (copie)', description=source.description, start_date=start, deadline=deadline, status='planning')
        role_map = {role.name: ProjectRole.objects.create(project=clone, name=role.name, description=role.description) for role in source.roles.all()}
        for task in source.tasks.all():
            delta = start - source.start_date
            Task.objects.create(project=clone, title=task.title, description=task.description, status='todo', priority=task.priority, start_date=(task.start_date + delta) if task.start_date else None, deadline=(task.deadline + delta) if task.deadline else None, estimated_hours=task.estimated_hours, created_by=request.user)
        for item in source.milestones.all():
            delta = start - source.start_date
            ProjectMilestone.objects.create(project=clone, title=item.title, description=item.description, start_date=item.start_date+delta, due_date=item.due_date+delta, status='pending')
        ProjectActivity.objects.create(project=clone, actor=request.user, event='created_from_copy', description=f'Projet créé à partir de « {source.title} ».')
    messages.success(request, 'Le projet et sa structure ont été copiés sans membres ni historique.')
    return redirect('collaboration:project-detail', pk=clone.pk)


@login_required
def project_contribution_report(request, pk):
    """Rapport de contribution par membre (CSV, séparateur « ; » pour Excel FR)."""
    project = get_object_or_404(Project.objects.filter(group__members__user=request.user, group__members__status='active').distinct(), pk=pk)
    from collaboration.services.insights_service import contribution_report_rows
    header, rows = contribution_report_rows(project)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="projet-{project.pk}-contributions.csv"'
    response.write('﻿')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Rapport de contribution', project.title])
    writer.writerow(['Généré le', timezone.localtime().strftime('%d/%m/%Y %H:%M')])
    writer.writerow([])
    writer.writerow(header)
    writer.writerows(rows)
    return response


@login_required
def project_report(request, pk):
    project = get_object_or_404(Project.objects.filter(group__members__user=request.user, group__members__status='active').distinct(), pk=pk)
    # Rapport CSV lisible directement dans Excel (FR) : BOM UTF-8 une seule fois, séparateur « ; ».
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="projet-{project.pk}-rapport.csv"'
    response.write('﻿')
    writer = csv.writer(response, delimiter=';')
    dashboard = get_project_dashboard(project)
    status_labels = dict(Task.STATUS_CHOICES)
    priority_labels = dict(Task.PRIORITY_CHOICES)
    writer.writerow(['Projet', project.title])
    writer.writerow(['Description', project.description])
    writer.writerow(['Statut', project.get_status_display()])
    writer.writerow(['Avancement (%)', dashboard['progress']])
    writer.writerow(['Début', project.start_date])
    writer.writerow(['Échéance', project.deadline])
    writer.writerow([])
    writer.writerow(['Statut des tâches', 'Nombre'])
    for status, count in dashboard['task_statistics'].items():
        writer.writerow([status_labels.get(status, 'Total' if status == 'total' else status), count])
    writer.writerow([])
    writer.writerow(['Tâche', 'Statut', 'Priorité', 'Échéance', 'Assignée à'])
    tasks = project.tasks.prefetch_related('assignments__project_member__group_member__user').order_by('deadline', 'title')
    for task in tasks:
        assignees = ', '.join(
            a.project_member.group_member.user.get_full_name() or a.project_member.group_member.user.get_username()
            for a in task.assignments.all()
        )
        writer.writerow([task.title, task.get_status_display(), task.get_priority_display(), task.deadline, assignees])
    writer.writerow([])
    writer.writerow(['Jalon', 'Début', 'Échéance', 'Statut'])
    for milestone in project.milestones.all():
        writer.writerow([milestone.title, milestone.start_date, milestone.due_date, milestone.get_status_display()])
    writer.writerow([])
    writer.writerow(['Membre', 'Rôle'])
    for member in project.members.select_related('group_member__user', 'role'):
        user = member.group_member.user
        writer.writerow([user.get_full_name() or user.get_username(), member.role.name])
    return response


def _decimal_field(raw, label, *, minimum):
    from decimal import Decimal, InvalidOperation
    try:
        value = Decimal(str(raw).strip().replace(',', '.'))
    except (InvalidOperation, ValueError):
        raise ValueError(f'{label} doit être un nombre valide.')
    if value < minimum or value > Decimal('99999999'):
        raise ValueError(f'{label} est hors limites.')
    return value.quantize(Decimal('0.01'))


def _manage_objective(project, user, action, data):
    """Objectifs mesurables : le responsable les crée/supprime, tout membre du projet met à jour l'avancement."""
    is_leader = _project_leader(project, user)
    if action == 'objective_add':
        if not is_leader:
            raise ValueError('Seul le responsable du groupe peut définir les objectifs.')
        title = (data.get('title') or '').strip()
        if not title or len(title) > 200:
            raise ValueError('L’objectif doit contenir entre 1 et 200 caractères.')
        due_date = parse_date(data.get('due_date') or '') if data.get('due_date') else None
        objective = ProjectObjective.objects.create(
            project=project, title=title, unit=(data.get('unit') or '').strip()[:40],
            target_value=_decimal_field(data.get('target_value'), 'La valeur cible', minimum=Decimal('0.01')),
            due_date=due_date, created_by=user)
        ProjectActivity.objects.create(project=project, actor=user, event='objective_created',
            description=f'Objectif défini : {objective.title}.')
        return objective
    objective = get_object_or_404(ProjectObjective, pk=data.get('objective'), project=project)
    if action == 'objective_delete':
        if not is_leader:
            raise ValueError('Seul le responsable du groupe peut supprimer un objectif.')
        ProjectActivity.objects.create(project=project, actor=user, event='objective_deleted',
            description=f'Objectif supprimé : {objective.title}.')
        objective.delete()
        return None
    if not is_leader and not ProjectMember.objects.filter(
            project=project, group_member__user=user, group_member__status='active').exists():
        raise ValueError('Seuls les membres du projet peuvent mettre à jour un objectif.')
    was_achieved = objective.achieved
    objective.current_value = _decimal_field(data.get('current_value'), 'La valeur atteinte', minimum=Decimal('0'))
    objective.save(update_fields=['current_value', 'updated_at'])
    description = (f'Objectif atteint : {objective.title} 🎯' if objective.achieved and not was_achieved
        else f'Objectif « {objective.title} » : {objective.current_value} / {objective.target_value} {objective.unit}'.strip())
    ProjectActivity.objects.create(project=project, actor=user, event='objective_progress', description=description[:255])
    return objective


class ProjectManageView(LoginRequiredMixin, View):
    @transaction.atomic
    def post(self, request, pk):
        project = get_object_or_404(Project.objects.select_related('group'), pk=pk)
        if project.archived_at:
            messages.error(request, 'Un projet archivé ne peut pas être modifié.')
            return redirect('collaboration:project-detail', pk=pk)
        action = request.POST.get('action')
        try:
            if action == 'create_role':
                role = create_project_role(project, request.user, request.POST.get('name', ''), request.POST.get('description', ''))
                ProjectActivity.objects.create(project=project, actor=request.user, event='role_created', description=f"Rôle créé : {request.POST.get('name', '')}")
                record_audit_event(
                    request.user, 'project_role_created', role,
                    f'{request.user.get_username()} a créé le rôle {role.name}.',
                    new_value={'name': role.name},
                )
                messages.success(request, 'Le rôle du projet a été créé.')
            elif action == 'assign_role':
                member = GroupMember.objects.get(pk=request.POST.get('group_member'), group=project.group)
                role = ProjectRole.objects.get(pk=request.POST.get('role'), project=project)
                previous_assignment = ProjectMember.objects.filter(
                    project=project, group_member=member
                ).select_related('role').first()
                assignment = assign_project_role(project, member, role, request.user)
                ProjectActivity.objects.create(project=project, actor=request.user, event='member_assigned', description=f'{member.user.get_username()} a rejoint le projet avec le rôle {role.name}.')
                record_audit_event(
                    request.user, 'project_role_assigned', assignment,
                    f'{request.user.get_username()} a attribué le rôle {role.name} à {member.user.get_username()}.',
                    previous_value={'role': previous_assignment.role.name} if previous_assignment else {},
                    new_value={'role': role.name},
                )
                messages.success(request, 'Le membre et son rôle ont été ajoutés au projet.')
            elif action == 'remove_member':
                assignment = ProjectMember.objects.get(pk=request.POST.get('project_member'), project=project)
                if not GroupMember.objects.filter(group=project.group, user=request.user, role='leader', status='active').exists():
                    raise ValueError('Seul le responsable du groupe peut retirer un membre du projet.')
                member_name = assignment.group_member.user.get_username()
                record_audit_event(
                    request.user, 'project_member_removed', assignment,
                    f'{request.user.get_username()} a retiré {member_name} du projet.',
                    previous_value={'role': assignment.role.name},
                )
                assignment.delete()
                ProjectActivity.objects.create(project=project, actor=request.user, event='member_removed', description=f'{member_name} a quitté le projet.')
                messages.success(request, 'Le membre a été retiré du projet.')
            elif action == 'delete_role':
                role = ProjectRole.objects.get(pk=request.POST.get('role'), project=project)
                if not GroupMember.objects.filter(group=project.group, user=request.user, role='leader', status='active').exists():
                    raise ValueError('Seul le responsable du groupe peut supprimer un rôle.')
                if role.assigned_members.exists():
                    raise ValueError('Ce rôle est encore attribué à des membres.')
                role_name = role.name
                record_audit_event(
                    request.user, 'project_role_deleted', role,
                    f'{request.user.get_username()} a supprimé le rôle {role_name}.',
                    previous_value={'name': role_name},
                )
                role.delete()
                ProjectActivity.objects.create(project=project, actor=request.user, event='role_deleted', description=f'Rôle supprimé : {role_name}.')
                messages.success(request, 'Le rôle a été supprimé.')
            elif action == 'update_capacity':
                assignment = ProjectMember.objects.get(pk=request.POST.get('project_member'), project=project)
                if not GroupMember.objects.filter(group=project.group, user=request.user, role='leader', status='active').exists():
                    raise ValueError('Seul le responsable du groupe peut modifier les capacités.')
                previous_capacity = assignment.weekly_capacity_hours
                raw_capacity = request.POST.get('weekly_capacity_hours', '').strip()
                if raw_capacity:
                    from decimal import Decimal, InvalidOperation
                    try:
                        capacity = Decimal(raw_capacity)
                    except InvalidOperation:
                        raise ValueError('La capacité doit être un nombre d’heures valide.')
                    if capacity < 0 or capacity > 9999:
                        raise ValueError('La capacité hebdomadaire doit être comprise entre 0 et 9999 heures.')
                else:
                    capacity = None
                assignment.weekly_capacity_hours = capacity
                assignment.save(update_fields=['weekly_capacity_hours'])
                record_audit_event(
                    request.user, 'project_capacity_modified', assignment,
                    f'{request.user.get_username()} a modifié la capacité de {assignment.group_member.user.get_username()}.',
                    previous_value={'weekly_capacity_hours': str(previous_capacity) if previous_capacity is not None else None},
                    new_value={'weekly_capacity_hours': str(capacity) if capacity is not None else None},
                )
                messages.success(request, 'La capacité hebdomadaire a été mise à jour.')
            elif action in ('objective_add', 'objective_progress', 'objective_delete'):
                _manage_objective(project, request.user, action, request.POST)
                messages.success(request, {'objective_add': 'Objectif ajouté.',
                    'objective_progress': 'Avancement de l’objectif mis à jour.',
                    'objective_delete': 'Objectif supprimé.'}[action])
            else:
                raise ValueError('Cette action n’est pas disponible.')
        except (ValueError, GroupMember.DoesNotExist, ProjectRole.DoesNotExist, ProjectMember.DoesNotExist) as exc:
            messages.error(request, str(exc) or 'Les informations soumises sont invalides.')
        return redirect('collaboration:project-detail', pk=pk)


class ProjectFormAccessMixin(ActiveMemberQuerysetMixin):
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['group'].queryset = Group.objects.filter(
            members__user=self.request.user, members__status='active', members__role='leader'
        ).distinct()
        return form


class ProjectCreateView(PageContextMixin, ProjectFormAccessMixin, CreateView):
    model = Project
    form_class = ProjectForm
    template_name = 'collaboration/projects/form.html'
    section_name = 'Projects'
    page_title = 'Créer un projet'
    submit_label = 'Créer le projet'

    def form_valid(self, form):
        try:
            self.object = create_project(
                form.cleaned_data['group'], self.request.user,
                form.cleaned_data['title'], form.cleaned_data['description'],
                form.cleaned_data['start_date'], form.cleaned_data['deadline'],
            )
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, 'Le projet a été créé.')
        return redirect('collaboration:project-list')


class ProjectLeaderMixin(ActiveMemberQuerysetMixin):
    def get_queryset(self):
        return Project.objects.filter(group__members__user=self.request.user, group__members__status='active', group__members__role='leader').select_related('group').distinct()


class ProjectUpdateView(ProjectLeaderMixin, PageContextMixin, UpdateView):
    model = Project
    form_class = ProjectForm
    template_name = 'collaboration/projects/form.html'
    section_name = 'Projects'
    page_title = 'Modifier le projet'
    submit_label = 'Enregistrer les modifications'

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['group'].disabled = True
        return form

    def form_valid(self, form):
        try:
            self.object = update_project(
                self.get_object(), self.request.user,
                title=form.cleaned_data['title'], description=form.cleaned_data['description'],
                start_date=form.cleaned_data['start_date'], deadline=form.cleaned_data['deadline'],
                status=form.cleaned_data['status'],
            )
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, 'Le projet a été mis à jour.')
        return redirect('collaboration:project-list')


class ProjectDeleteView(ProjectLeaderMixin, DeleteView):
    model = Project
    template_name = 'collaboration/projects/confirm_delete.html'
    success_url = reverse_lazy('collaboration:project-list')

    def form_valid(self, form):
        try:
            delete_project(self.object, self.request.user)
        except ValueError as exc:
            messages.error(self.request, str(exc))
            return redirect('collaboration:project-list')
        messages.success(self.request, 'Le projet a été supprimé.')
        return redirect(self.success_url)


class TaskListView(ActiveMemberQuerysetMixin, ListView):
    model = Task
    template_name = 'collaboration/tasks/list.html'
    paginate_by = 20

    def get_queryset(self):
        queryset = Task.objects.filter(project__group__in=self.member_groups(), project__archived_at__isnull=True).select_related('project').prefetch_related('labels', 'assignments__project_member__group_member__user').distinct()
        query = self.request.GET.get('q', '').strip()
        status = self.request.GET.get('status', '')
        priority = self.request.GET.get('priority', '')
        project = self.request.GET.get('project', '')
        label = self.request.GET.get('label', '')
        due = self.request.GET.get('due', '')
        if query:
            queryset = queryset.filter(Q(title__icontains=query) | Q(description__icontains=query))
        if status in dict(Task.STATUS_CHOICES):
            queryset = queryset.filter(status=status)
        if priority in dict(Task.PRIORITY_CHOICES):
            queryset = queryset.filter(priority=priority)
        if project.isdigit():
            queryset = queryset.filter(project_id=project)
        if label.isdigit():
            queryset = queryset.filter(labels__pk=label)
        if due == 'overdue':
            queryset = queryset.filter(deadline__lt=timezone.localdate()).exclude(status='completed')
        elif due == 'upcoming':
            queryset = queryset.filter(deadline__gte=timezone.localdate(), deadline__lte=timezone.localdate() + timedelta(days=7)).exclude(status='completed')
        return queryset

    def get_template_names(self):
        if self.request.GET.get('view') == 'kanban':
            return ['collaboration/tasks/kanban.html']
        if self.request.GET.get('view') == 'calendar':
            return ['collaboration/tasks/calendar.html']
        return [self.template_name]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        projects = Project.objects.filter(group__in=self.member_groups(), archived_at__isnull=True).order_by('title')
        task_labels = TaskLabel.objects.filter(project__group__in=self.member_groups()).distinct()
        reminders = TaskReminder.objects.filter(recipient=self.request.user, viewed_at__isnull=True,
            task__project__group__in=self.member_groups()).select_related('task', 'task__project').order_by('deadline')[:10]
        month_value = self.request.GET.get('month', '')
        try:
            year, month = [int(part) for part in month_value.split('-', 1)]
            month_start = timezone.datetime(year, month, 1).date()
        except (ValueError, TypeError):
            month_start = timezone.localdate().replace(day=1)
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        previous_month = (month_start - timedelta(days=1)).replace(day=1)
        month_tasks = list(self.get_queryset().filter(deadline__gte=month_start, deadline__lt=next_month))
        import calendar as calendar_module
        cal = calendar_module.Calendar(firstweekday=0)
        calendar_weeks = [[{'date': day, 'tasks': [task for task in month_tasks if task.deadline == day]} for day in week] for week in cal.monthdatescalendar(month_start.year, month_start.month)]
        context.update({
            'projects': projects, 'filters': self.request.GET, 'task_labels': task_labels,
            'status_choices': Task.STATUS_CHOICES,
            'priority_choices': Task.PRIORITY_CHOICES,
            'calendar_weeks': calendar_weeks, 'calendar_month': month_start,
            'previous_month': previous_month, 'next_month': next_month,
            'today': timezone.localdate(),
            'task_reminders': reminders,
            'kanban_columns': [
                (value, label, self.get_queryset().filter(status=value))
                for value, label in Task.STATUS_CHOICES
            ],
        })
        return context


class TaskDetailView(ActiveMemberQuerysetMixin, DetailView):
    model = Task
    template_name = 'collaboration/tasks/detail.html'

    def get_queryset(self):
        return Task.objects.filter(project__group__in=self.member_groups()).select_related('project').prefetch_related('assignments__project_member__group_member__user').distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['project_members'] = ProjectMember.objects.filter(
            project=self.object.project, group_member__status='active'
        ).select_related('group_member__user', 'role')
        context['is_project_leader'] = GroupMember.objects.filter(
            group=self.object.project.group, user=self.request.user,
            role='leader', status='active'
        ).exists()
        context['can_update_status'] = context['is_project_leader'] or TaskAssignment.objects.filter(
            task=self.object, project_member__group_member__user=self.request.user,
            project_member__group_member__status='active'
        ).exists()
        context['subtask_progress'] = {
            'total': self.object.subtasks.count(),
            'completed': self.object.subtasks.filter(status='completed').count(),
        }
        context['blocked_by'] = self.object.depends_on.exclude(status='completed')
        comments = list(self.object.comments.filter(parent__isnull=True).select_related('author').prefetch_related(
            'replies__author', 'replies__reactions', 'reactions'))
        attach_reaction_summary(comments, self.request.user)
        for comment in comments:
            attach_reaction_summary(comment.replies.all(), self.request.user)
        context['comments'] = comments
        context['recent_task_activity'] = self.object.activity.select_related('actor')[:20]
        context['assignment_history'] = self.object.assignment_history.select_related('actor')[:15]
        context['task_labels'] = TaskLabel.objects.filter(project=self.object.project)
        context['other_tasks'] = Task.objects.filter(project=self.object.project).exclude(pk=self.object.pk).order_by('deadline')
        context['attachments'] = self.object.attachments.select_related('uploaded_by')
        context['task_reminders'] = self.object.reminders.filter(recipient=self.request.user, viewed_at__isnull=True)
        context['hours_delta'] = (self.object.actual_hours or 0) - (self.object.estimated_hours or 0)
        context['today'] = timezone.localdate()
        return context


class TaskAssignmentManageView(LoginRequiredMixin, View):
    def post(self, request, pk):
        task = get_object_or_404(Task.objects.select_related('project__group'), pk=pk)
        try:
            member = ProjectMember.objects.get(pk=request.POST.get('project_member'), project=task.project)
            if request.POST.get('action') == 'assign':
                assign_task(task, member, request.user)
                messages.success(request, 'La tâche a été affectée au membre.')
            elif request.POST.get('action') == 'unassign':
                unassign_task(task, member, request.user)
                messages.success(request, 'L’affectation a été retirée.')
            else:
                raise ValueError('Cette action n’est pas disponible.')
        except (ValueError, ProjectMember.DoesNotExist) as exc:
            messages.error(request, str(exc) or 'Le membre sélectionné ne fait pas partie du projet.')
        return redirect('collaboration:task-detail', pk=pk)


class TaskStatusView(LoginRequiredMixin, View):
    def post(self, request, pk):
        task = get_object_or_404(Task.objects.select_related('project__group'), pk=pk)
        try:
            update_task_status(task, request.user, request.POST.get('status'))
            if request.headers.get('Accept') == 'application/json':
                task.refresh_from_db()
                return JsonResponse({'ok': True, 'status': task.status, 'label': task.get_status_display()})
            messages.success(request, 'L’avancement de la tâche a été mis à jour.')
        except ValueError as exc:
            if request.headers.get('Accept') == 'application/json':
                return JsonResponse({'ok': False, 'error': str(exc)}, status=403 if 'chargé' in str(exc) or 'responsable' in str(exc) else 400)
            messages.error(request, str(exc))
        return redirect('collaboration:task-detail', pk=pk)


class TaskInteractionView(LoginRequiredMixin, View):
    def post(self, request, pk, action):
        task = get_object_or_404(Task.objects.select_related('project__group'), pk=pk)
        membership = GroupMember.objects.filter(group=task.project.group, user=request.user, status='active').exists()
        leader = _project_leader(task.project, request.user)
        if not membership:
            raise Http404
        if task.project.archived_at:
            messages.error(request, 'Un projet archivé ne peut pas être modifié.')
            return redirect('collaboration:task-detail', pk=pk)
        try:
            if action in ('comment', 'reply'):
                parent = None
                if action == 'reply':
                    parent = get_object_or_404(TaskComment, pk=request.POST.get('parent'), task=task)
                    if parent.parent_id:
                        raise ValueError('Les réponses doivent être rattachées au commentaire principal.')
                body = request.POST.get('body', '').strip()
                if not body or len(body) > 5000:
                    raise ValueError('Le commentaire doit contenir entre 1 et 5000 caractères.')
                comment = TaskComment.objects.create(task=task, author=request.user, parent=parent, body=body)
                notify_task_comment_mentions(comment, request.user)
                record_task_activity(task, request.user, 'commented', 'Commentaire ajouté.')
                messages.success(request, 'Commentaire ajouté.')
            elif action in ('comment-edit', 'comment-delete'):
                comment = get_object_or_404(TaskComment, pk=request.POST.get('comment'), task=task)
                if comment.author_id != request.user.pk and not leader:
                    raise ValueError('Vous ne pouvez modifier que vos propres commentaires.')
                if action == 'comment-delete':
                    record_task_activity(task, request.user, 'comment_deleted', 'Commentaire supprimé.')
                    comment.delete()
                    messages.success(request, 'Commentaire supprimé.')
                else:
                    body = request.POST.get('body', '').strip()
                    if not body or len(body) > 5000:
                        raise ValueError('Le commentaire doit contenir entre 1 et 5000 caractères.')
                    comment.body = body
                    comment.save(update_fields=['body', 'updated_at'])
                    notify_task_comment_mentions(comment, request.user)
                    record_task_activity(task, request.user, 'comment_edited', 'Commentaire modifié.')
                    messages.success(request, 'Commentaire modifié.')
            elif action == 'comment-react':
                comment = get_object_or_404(TaskComment, pk=request.POST.get('comment'), task=task)
                toggle_reaction(TaskCommentReaction, 'comment', comment, request.user, request.POST.get('reaction'))
                return redirect(reverse('collaboration:task-detail', args=[pk]) + f'#comment-{comment.parent_id or comment.pk}')
            elif action == 'subtask':
                if not leader:
                    raise ValueError('Seul le responsable du groupe peut créer une sous-tâche.')
                title = request.POST.get('title', '').strip()
                child = create_task(task.project, request.user, title, request.POST.get('description', ''),
                    task.start_date, task.deadline, request.POST.get('priority', 'medium'))
                set_task_parent(child, task, request.user)
                messages.success(request, 'Sous-tâche créée.')
            elif action == 'dependency-add':
                if not leader:
                    raise ValueError('Seul le responsable du groupe peut gérer les dépendances.')
                prerequisite = get_object_or_404(Task, pk=request.POST.get('prerequisite'), project=task.project)
                add_task_dependency(task, prerequisite, request.user)
                record_task_activity(task, request.user, 'dependency_added', f'Dépendance ajoutée : {prerequisite.title}.')
                messages.success(request, 'Dépendance ajoutée.')
            elif action == 'dependency-remove':
                if not leader:
                    raise ValueError('Seul le responsable du groupe peut gérer les dépendances.')
                prerequisite = get_object_or_404(Task, pk=request.POST.get('prerequisite'), project=task.project)
                task.depends_on.remove(prerequisite)
                record_task_activity(task, request.user, 'dependency_removed', f'Dépendance retirée : {prerequisite.title}.')
                messages.success(request, 'Dépendance retirée.')
            else:
                raise ValueError('Action non disponible.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:task-detail', pk=pk)


class TaskReminderAcknowledgeView(LoginRequiredMixin, View):
    def post(self, request, pk):
        reminder = get_object_or_404(TaskReminder, pk=pk, recipient=request.user)
        reminder.viewed_at = timezone.now()
        reminder.save(update_fields=['viewed_at'])
        return redirect('collaboration:task-detail', pk=reminder.task_id)


class TaskLabelManageView(LoginRequiredMixin, View):
    def post(self, request, pk):
        task = get_object_or_404(Task.objects.select_related('project__group'), pk=pk)
        if not _project_leader(task.project, request.user) or task.project.archived_at:
            messages.error(request, 'Seul le responsable peut gérer les étiquettes du projet actif.')
            return redirect('collaboration:task-detail', pk=pk)
        action = request.POST.get('action')
        if action == 'create':
            name = request.POST.get('name', '').strip()[:40]
            color = request.POST.get('color', '#64748b')
            import re
            if name and re.fullmatch(r'#[0-9a-fA-F]{6}', color):
                TaskLabel.objects.get_or_create(project=task.project, name=name, defaults={'color': color})
                messages.success(request, 'Étiquette créée.')
            else:
                messages.error(request, 'Saisissez un nom et une couleur hexadécimale valide.')
        elif action == 'delete':
            TaskLabel.objects.filter(project=task.project, pk=request.POST.get('label')).delete()
            messages.success(request, 'Étiquette supprimée.')
        return redirect('collaboration:task-detail', pk=pk)


class TaskAttachmentView(LoginRequiredMixin, View):
    MAX_SIZE = 10 * 1024 * 1024

    def post(self, request, pk, attachment_pk=None):
        task = get_object_or_404(Task.objects.select_related('project__group'), pk=pk)
        if task.project.archived_at or not GroupMember.objects.filter(group=task.project.group, user=request.user, status='active').exists():
            raise Http404
        if request.POST.get('action') == 'delete':
            attachment = get_object_or_404(TaskAttachment, pk=attachment_pk or request.POST.get('attachment'), task=task)
            if attachment.uploaded_by_id != request.user.pk and not _project_leader(task.project, request.user):
                raise Http404
            attachment.file.delete(save=False)
            attachment.delete()
            messages.success(request, 'Fichier supprimé.')
            return redirect('collaboration:task-detail', pk=pk)
        upload = request.FILES.get('file')
        if not upload or upload.size > self.MAX_SIZE:
            messages.error(request, 'Choisissez un fichier de 10 Mo maximum.')
            return redirect('collaboration:task-detail', pk=pk)
        attachment = TaskAttachment(task=task, uploaded_by=request.user, file=upload,
            original_name=upload.name.rsplit('\\', 1)[-1].rsplit('/', 1)[-1], size=upload.size)
        try:
            attachment.full_clean()
            attachment.save()
            record_task_activity(task, request.user, 'attachment_added', f'Fichier ajouté : {attachment.original_name}.')
            messages.success(request, 'Fichier ajouté.')
        except Exception as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:task-detail', pk=pk)

    def get(self, request, pk, attachment_pk=None):
        attachment = get_object_or_404(TaskAttachment.objects.select_related('task__project__group'), pk=attachment_pk, task_id=pk)
        if not GroupMember.objects.filter(group=attachment.task.project.group, user=request.user, status='active').exists():
            raise Http404
        response = FileResponse(attachment.file.open('rb'), as_attachment=True, filename=attachment.original_name)
        return response


class SharedFileListView(LoginRequiredMixin, ListView):
    model = SharedFile
    template_name = 'collaboration/files/list.html'
    context_object_name = 'files'
    paginate_by = 24

    def get_queryset(self):
        queryset = visible_shared_files(self.request.user, include_deleted=self.request.GET.get('deleted') == '1')
        group_id, project_id = self.request.GET.get('group'), self.request.GET.get('project')
        if group_id and group_id.isdigit():
            queryset = queryset.filter(Q(group_id=group_id) | Q(project__group_id=group_id))
        if project_id and project_id.isdigit():
            queryset = queryset.filter(project_id=project_id)
        search = self.request.GET.get('q', '').strip()
        if search:
            queryset = queryset.filter(original_name__icontains=search)
        extension = self.request.GET.get('type', '').lower().lstrip('.')
        if extension in SharedFile.ALLOWED_EXTENSIONS:
            queryset = queryset.filter(original_name__iendswith='.' + extension)
        ordering = {'name': 'original_name', '-name': '-original_name', 'date': 'created_at',
            '-date': '-created_at', 'owner': 'owner__username', '-owner': '-owner__username'}.get(
                self.request.GET.get('sort', '-date'), '-created_at')
        return queryset.order_by(ordering, '-pk')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        group_id, project_id = self.request.GET.get('group', ''), self.request.GET.get('project', '')
        context.update({
            'search_query': self.request.GET.get('q', ''), 'selected_type': self.request.GET.get('type', ''),
            'selected_sort': self.request.GET.get('sort', '-date'),
            'layout': 'list' if self.request.GET.get('layout') == 'list' else 'grid',
            'include_deleted': self.request.GET.get('deleted') == '1',
            'file_types': [(extension, extension.upper()) for extension in SharedFile.ALLOWED_EXTENSIONS],
            'group_scope': get_object_or_404(Group, pk=group_id, pk__in=accessible_group_ids(self.request.user)) if group_id.isdigit() else None,
            'project_scope': get_object_or_404(Project.objects.filter(
                Q(pk__in=accessible_project_ids(self.request.user)) | Q(group__members__user=self.request.user,
                    group__members__status='active', group__members__role='leader')).distinct(), pk=project_id) if project_id.isdigit() else None,
        })
        return context


class GroupSharedFileListView(SharedFileListView):
    def get(self, request, *args, **kwargs):
        self.scope_group = get_object_or_404(Group, pk=kwargs['pk'])
        if not GroupMember.objects.filter(group=self.scope_group, user=request.user, status='active').exists():
            raise Http404
        request.GET = request.GET.copy()
        request.GET['group'] = str(self.scope_group.pk)
        return super().get(request, *args, **kwargs)


class ProjectSharedFileListView(SharedFileListView):
    def get(self, request, *args, **kwargs):
        self.scope_project = get_object_or_404(Project.objects.select_related('group'), pk=kwargs['pk'])
        is_leader = GroupMember.objects.filter(group=self.scope_project.group, user=request.user,
            role='leader', status='active').exists()
        is_project_member = ProjectMember.objects.filter(project=self.scope_project,
            group_member__user=request.user, group_member__status='active').exists()
        if not (is_leader or is_project_member):
            raise Http404
        request.GET = request.GET.copy()
        request.GET['project'] = str(self.scope_project.pk)
        return super().get(request, *args, **kwargs)


class SharedFileUploadView(LoginRequiredMixin, View):
    template_name = 'collaboration/files/upload.html'

    def _form(self, request, data=None, files=None):
        groups = Group.objects.filter(pk__in=accessible_group_ids(request.user), archived_at__isnull=True).exclude(status='archived')
        projects = Project.objects.filter(pk__in=accessible_project_ids(request.user), archived_at__isnull=True)
        leader_group_ids = GroupMember.objects.filter(user=request.user, status='active', role='leader').values('group_id')
        projects = (projects | Project.objects.filter(group_id__in=leader_group_ids, archived_at__isnull=True)).distinct()
        return SharedFileUploadForm(data, files, groups=groups, projects=projects)

    def get(self, request):
        form = self._form(request)
        group_id, project_id = request.GET.get('group', ''), request.GET.get('project', '')
        if group_id.isdigit() and form.fields['group'].queryset.filter(pk=group_id).exists():
            form.fields['group'].initial = group_id
        if project_id.isdigit() and form.fields['project'].queryset.filter(pk=project_id).exists():
            form.fields['project'].initial = project_id
        return render(request, self.template_name, {'form': form})

    def post(self, request):
        form = self._form(request, request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {'form': form})
        group, project = form.cleaned_data['group'], form.cleaned_data['project']
        upload = form.cleaned_data['file']
        shared_file = SharedFile(group=group, project=project, owner=request.user,
            original_name=safe_display_name(upload.name), size=upload.size,
            visibility=form.cleaned_data['visibility'], file=upload)
        try:
            shared_file.full_clean()
            shared_file.save()
        except Exception as exc:
            form.add_error(None, str(exc))
            return render(request, self.template_name, {'form': form})
        record_audit_event(
            request.user, 'file_uploaded', shared_file,
            f'{request.user.get_username()} a ajouté le fichier {shared_file.original_name}.',
            new_value={'name': shared_file.original_name, 'visibility': shared_file.visibility},
        )
        messages.success(request, 'Fichier ajouté à la bibliothèque.')
        return redirect('collaboration:shared-file-detail', pk=shared_file.pk)


class SharedFileDetailView(LoginRequiredMixin, DetailView):
    model = SharedFile
    template_name = 'collaboration/files/detail.html'
    context_object_name = 'shared_file'

    def get_queryset(self):
        return visible_shared_files(self.request.user, include_deleted=True)

    def get_object(self, queryset=None):
        shared_file = super().get_object(queryset)
        if not can_view_shared_file(self.request.user, shared_file) and not (
            shared_file.deleted_at and can_manage_shared_file(self.request.user, shared_file)
        ):
            raise Http404
        return shared_file

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        shared_file = self.object
        extension = shared_file.file_type.lower()
        context['can_manage_file'] = can_manage_shared_file(self.request.user, shared_file)
        context['preview_url'] = reverse('collaboration:shared-file-preview', args=[shared_file.pk]) if extension in ('png', 'jpg', 'jpeg', 'gif', 'webp') and not shared_file.deleted_at else ''
        return context


class SharedFileContentView(LoginRequiredMixin, View):
    preview = False

    def get(self, request, pk):
        shared_file = get_object_or_404(SharedFile.objects.select_related('group', 'project__group', 'owner'), pk=pk, deleted_at__isnull=True)
        if not can_view_shared_file(request.user, shared_file):
            raise Http404
        extension = shared_file.file_type.lower()
        if self.preview and extension not in ('png', 'jpg', 'jpeg', 'gif', 'webp'):
            raise Http404
        content_type = mimetypes.guess_type(shared_file.original_name)[0] or 'application/octet-stream'
        response = FileResponse(shared_file.file.open('rb'), as_attachment=not self.preview,
            filename=shared_file.original_name, content_type=content_type)
        response['X-Content-Type-Options'] = 'nosniff'
        if self.preview:
            response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response


class SharedFileActionView(LoginRequiredMixin, View):
    def post(self, request, pk):
        shared_file = get_object_or_404(SharedFile.objects.select_related('group', 'project__group'), pk=pk)
        action = request.POST.get('action')
        try:
            if action == 'rename':
                rename_shared_file(shared_file, request.user, request.POST.get('name', ''))
                messages.success(request, 'Nom du fichier mis à jour.')
            elif action == 'delete':
                soft_delete_shared_file(shared_file, request.user)
                messages.success(request, 'Fichier déplacé dans les éléments supprimés.')
            elif action == 'restore':
                restore_shared_file(shared_file, request.user)
                messages.success(request, 'Fichier restauré.')
            else:
                raise ValueError('Action non reconnue.')
        except PermissionError:
            raise Http404
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:shared-file-detail', pk=shared_file.pk)


class MeetingDetailView(ActiveMemberQuerysetMixin, DetailView):
    model = Meeting
    template_name = 'collaboration/meetings/detail.html'

    def get_queryset(self):
        groups = self.member_groups()
        return Meeting.objects.filter(Q(project__group__in=groups) | Q(group__in=groups)).select_related('project__group', 'group', 'organizer').prefetch_related('attendances__group_member__user').distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['my_attendance'] = MeetingAttendance.objects.filter(
            meeting=self.object, group_member__user=self.request.user
        ).first()
        context['meeting_decisions'] = get_meeting_decisions(self.object)
        context['meeting_minutes'] = MeetingMinutes.objects.filter(meeting=self.object).first()
        meeting_group = self.object.related_group
        context['meeting_group'] = meeting_group
        context['meeting_group_members'] = GroupMember.objects.filter(group=meeting_group, status='active').select_related('user')
        context['is_meeting_member'] = GroupMember.objects.filter(
            group=meeting_group, user=self.request.user, status='active'
        ).exists()
        context['is_organizer'] = self.object.organizer_id == self.request.user.id
        context['can_manage_meeting'] = context['is_organizer'] or GroupMember.objects.filter(
            group=meeting_group, user=self.request.user, role='leader', status='active'
        ).exists()
        invited_ids = self.object.attendances.values_list('group_member_id', flat=True)
        context['invite_candidates'] = context['meeting_group_members'].exclude(pk__in=invited_ids)
        context['can_record_presence'] = (context['can_manage_meeting'] and self.object.status != 'cancelled'
            and self.object.date <= timezone.localdate())
        context['presence_choices'] = MeetingAttendance.PRESENCE_CHOICES
        context['can_convert_action_items'] = bool(self.object.project_id and GroupMember.objects.filter(
            group=meeting_group, user=self.request.user, role='leader', status='active'
        ).exists())
        return context


class TaskFormAccessMixin(ActiveMemberQuerysetMixin):
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['project'].queryset = Project.objects.filter(group__in=self.member_groups()).select_related('group').distinct()
        return form


class TaskCreateView(PageContextMixin, TaskFormAccessMixin, CreateView):
    model = Task
    form_class = TaskForm
    template_name = 'collaboration/tasks/form.html'
    section_name = 'Tasks'
    page_title = 'Créer une tâche'
    submit_label = 'Créer la tâche'

    @transaction.atomic
    def form_valid(self, form):
        try:
            self.object = create_task(
                form.cleaned_data['project'], self.request.user,
                form.cleaned_data['title'], form.cleaned_data['description'],
                form.cleaned_data['start_date'], form.cleaned_data['deadline'],
                form.cleaned_data['priority'], form.cleaned_data['estimated_hours'],
            )
            self.object.actual_hours = form.cleaned_data['actual_hours']
            self.object.recurrence = form.cleaned_data['recurrence']
            self.object.recurrence_end = form.cleaned_data['recurrence_end']
            self.object.save(update_fields=['actual_hours', 'recurrence', 'recurrence_end', 'updated_at'])
            if form.cleaned_data['parent_task']:
                set_task_parent(self.object, form.cleaned_data['parent_task'], self.request.user)
            replace_task_dependencies(self.object, form.cleaned_data['depends_on'])
            self.object.labels.set(form.cleaned_data['labels'])
            if form.cleaned_data['status'] != 'todo':
                update_task_status(self.object, self.request.user, form.cleaned_data['status'])
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, 'La tâche a été créée.')
        return redirect('collaboration:task-list')


class TaskLeaderMixin(ActiveMemberQuerysetMixin):
    def get_queryset(self):
        return Task.objects.filter(project__group__members__user=self.request.user, project__group__members__status='active', project__group__members__role='leader').select_related('project', 'project__group').distinct()


class TaskUpdateView(TaskLeaderMixin, PageContextMixin, TaskFormAccessMixin, UpdateView):
    model = Task
    form_class = TaskForm
    template_name = 'collaboration/tasks/form.html'
    section_name = 'Tasks'
    page_title = 'Modifier la tâche'
    submit_label = 'Enregistrer les modifications'

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['project'].disabled = True
        return form

    @transaction.atomic
    def form_valid(self, form):
        try:
            self.object = update_task(
                self.get_object(), self.request.user,
                title=form.cleaned_data['title'], description=form.cleaned_data['description'],
                start_date=form.cleaned_data['start_date'], deadline=form.cleaned_data['deadline'],
                priority=form.cleaned_data['priority'], estimated_hours=form.cleaned_data['estimated_hours'],
                actual_hours=form.cleaned_data['actual_hours'],
            )
            self.object.recurrence = form.cleaned_data['recurrence']
            self.object.recurrence_end = form.cleaned_data['recurrence_end']
            self.object.save(update_fields=['recurrence', 'recurrence_end', 'updated_at'])
            set_task_parent(self.object, form.cleaned_data['parent_task'], self.request.user)
            replace_task_dependencies(self.object, form.cleaned_data['depends_on'])
            self.object.labels.set(form.cleaned_data['labels'])
            if form.cleaned_data['status'] != self.object.status:
                self.object = update_task_status(self.object, self.request.user, form.cleaned_data['status'])
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, 'La tâche a été mise à jour.')
        return redirect('collaboration:task-list')


class TaskDeleteView(TaskLeaderMixin, DeleteView):
    model = Task
    template_name = 'collaboration/tasks/confirm_delete.html'
    success_url = reverse_lazy('collaboration:task-list')

    def form_valid(self, form):
        try:
            delete_task(self.object, self.request.user)
        except ValueError as exc:
            messages.error(self.request, str(exc))
            return redirect('collaboration:task-list')
        messages.success(self.request, 'La tâche a été supprimée.')
        return redirect(self.success_url)


class MeetingListView(ActiveMemberQuerysetMixin, ListView):
    model = Meeting
    template_name = 'collaboration/meetings/list.html'

    def get_queryset(self):
        groups = self.member_groups()
        queryset = Meeting.objects.filter(Q(project__group__in=groups) | Q(group__in=groups)).select_related('project', 'group').distinct()
        period = self.request.GET.get('period', '')
        if period == 'upcoming':
            queryset = queryset.filter(date__gte=timezone.localdate())
        elif period == 'past':
            queryset = queryset.filter(date__lt=timezone.localdate())
        status = self.request.GET.get('status', '')
        if status in dict(Meeting.STATUS_CHOICES):
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['period'] = self.request.GET.get('period', '')
        context['status'] = self.request.GET.get('status', '')
        context['status_choices'] = Meeting.STATUS_CHOICES
        context['today'] = timezone.localdate()
        return context


class MeetingCalendarView(ActiveMemberQuerysetMixin, View):
    """Calendrier d'équipe : cartes des équipes, tableau des tâches et vue Mois / Semaine / Jour."""

    def get(self, request):
        from . import calendar_board as board
        anchor = parse_date(request.GET.get('date', '')) or timezone.localdate()
        view_mode = request.GET.get('view', 'week')
        if view_mode not in board.VIEWS:
            view_mode = 'week'
        period_start, period_end, days, previous_date, next_date = board.period_for(view_mode, anchor)

        all_groups = self.member_groups().filter(archived_at__isnull=True).distinct()
        groups, projects = all_groups, Project.objects.filter(group__in=all_groups, archived_at__isnull=True).select_related('group')
        selected_group = request.GET.get('group', '')
        selected_project = request.GET.get('project', '')
        selected_type = request.GET.get('type', '')
        if selected_group.isdigit():
            groups = groups.filter(pk=selected_group)
            projects = projects.filter(group_id=selected_group)
        if selected_project.isdigit():
            projects = projects.filter(pk=selected_project)
        if selected_type not in ('meeting', 'task', 'milestone'):
            selected_type = ''

        entries = board.collect_entries(projects, groups, period_start, period_end, selected_type)
        context = {
            'view_mode': view_mode, 'anchor': anchor, 'period_start': period_start,
            'period_last': period_end - timedelta(days=1),
            'previous_date': previous_date, 'next_date': next_date, 'today': timezone.localdate(),
            'team_cards': board.team_cards(groups),
            'board': board.status_board(projects) if selected_type in ('', 'task') else None,
            'groups': all_groups, 'projects': Project.objects.filter(group__in=all_groups, archived_at__isnull=True).order_by('title'),
            'selected_group': selected_group, 'selected_project': selected_project, 'selected_type': selected_type,
            'counts': {kind: sum(1 for e in entries if e['kind'] == kind) for kind in ('meeting', 'task', 'milestone')},
        }
        if view_mode == 'month':
            context['weeks'] = board.month_grid(days, entries, anchor)
        else:
            context['grid'] = board.time_grid(days, entries)
        return render(request, 'collaboration/meetings/calendar.html', context)


class MeetingFormAccessMixin(ActiveMemberQuerysetMixin):
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        groups = self.member_groups()
        form.fields['project'].queryset = Project.objects.filter(group__in=groups, archived_at__isnull=True).select_related('group').distinct()
        form.fields['group'].queryset = groups.filter(archived_at__isnull=True)
        return form


class MeetingCreateView(PageContextMixin, MeetingFormAccessMixin, CreateView):
    model = Meeting
    form_class = MeetingForm
    template_name = 'collaboration/meetings/form.html'
    section_name = 'Meetings'
    page_title = 'Planifier une réunion'
    submit_label = 'Planifier la réunion'

    def form_valid(self, form):
        try:
            self.object = create_meeting(
                form.cleaned_data['project'], self.request.user,
                form.cleaned_data['title'], form.cleaned_data['description'],
                form.cleaned_data['date'], form.cleaned_data['start_time'],
                form.cleaned_data['end_time'], form.cleaned_data['location'],
                form.cleaned_data['meeting_link'], agenda=form.cleaned_data['agenda'],
                group=form.cleaned_data['group'],
            )
            initialize_meeting_attendance(self.object, self.request.user)
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, 'La réunion a été planifiée.')
        return redirect('collaboration:meeting-list')


class MeetingOrganizerMixin(ActiveMemberQuerysetMixin):
    def get_queryset(self):
        user = self.request.user
        return Meeting.objects.filter(
            (
                Q(project__group__members__user=user, project__group__members__status='active')
                | Q(group__members__user=user, group__members__status='active')
            )
        ).filter(
            Q(organizer=user) |
            Q(project__group__members__user=user, project__group__members__role='leader',
                project__group__members__status='active') |
            Q(group__members__user=user, group__members__role='leader',
                group__members__status='active')
        ).select_related('project', 'group').distinct()


class MeetingUpdateView(MeetingOrganizerMixin, PageContextMixin, MeetingFormAccessMixin, UpdateView):
    model = Meeting
    form_class = MeetingForm
    template_name = 'collaboration/meetings/form.html'
    section_name = 'Meetings'
    page_title = 'Modifier la réunion'
    submit_label = 'Enregistrer les modifications'

    def form_valid(self, form):
        try:
            self.object = update_meeting(
                self.get_object(), self.request.user,
                title=form.cleaned_data['title'], description=form.cleaned_data['description'],
                date=form.cleaned_data['date'], start_time=form.cleaned_data['start_time'],
                end_time=form.cleaned_data['end_time'], location=form.cleaned_data['location'],
                meeting_link=form.cleaned_data['meeting_link'], status=form.cleaned_data['status'],
                agenda=form.cleaned_data['agenda'], project=form.cleaned_data['project'], group=form.cleaned_data['group'],
            )
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, 'La réunion a été mise à jour.')
        return redirect('collaboration:meeting-list')


class MeetingDeleteView(MeetingOrganizerMixin, DeleteView):
    model = Meeting
    template_name = 'collaboration/meetings/confirm_delete.html'
    success_url = reverse_lazy('collaboration:meeting-list')

    def form_valid(self, form):
        record_meeting_activity(self.object, self.request.user, 'meeting_deleted', f'Réunion supprimée : {self.object.title}.')
        record_audit_event(
            self.request.user, 'meeting_deleted', self.object,
            f'{self.request.user.get_username()} a supprimé la réunion {self.object.title}.',
            previous_value={'title': self.object.title, 'date': self.object.date.isoformat()},
        )
        self.object.delete()
        messages.success(self.request, 'La réunion a été supprimée.')
        return redirect(self.success_url)


class MeetingAttendanceResponseView(LoginRequiredMixin, View):
    def post(self, request, pk):
        meeting = get_object_or_404(Meeting.objects.select_related('project__group'), pk=pk)
        try:
            respond_to_meeting(meeting, request.user, request.POST.get('status'))
            messages.success(request, 'Votre présence a été mise à jour.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:meeting-detail', pk=pk)


class MeetingPresenceView(LoginRequiredMixin, View):
    def post(self, request, pk):
        meeting = get_object_or_404(Meeting.objects.select_related('project__group', 'group'), pk=pk)
        presences = {}
        for key, value in request.POST.items():
            if key.startswith('presence_') and key[9:].isdigit():
                presences[int(key[9:])] = value
        try:
            record_meeting_presence(meeting, request.user, presences)
            messages.success(request, 'Les présences ont été enregistrées.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:meeting-detail', pk=pk)


class MeetingMinutesView(LoginRequiredMixin, View):
    def post(self, request, pk):
        meeting = get_object_or_404(Meeting.objects.select_related('project__group'), pk=pk)
        minutes = MeetingMinutes.objects.filter(meeting=meeting).first()
        action = request.POST.get('action', 'save')
        try:
            if action == 'delete' and minutes:
                delete_meeting_minutes(minutes, request.user)
                messages.success(request, 'Le compte rendu a été supprimé.')
            elif minutes:
                update_meeting_minutes(
                    minutes, request.user, request.POST.get('discussion_summary', ''),
                    request.POST.get('decisions', ''), request.POST.get('action_items', ''),
                )
                messages.success(request, 'Le compte rendu a été mis à jour.')
            else:
                create_meeting_minutes(
                    meeting, request.user, request.POST.get('discussion_summary', ''),
                    request.POST.get('decisions', ''), request.POST.get('action_items', ''),
                )
                messages.success(request, 'Le compte rendu a été créé.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:meeting-detail', pk=pk)


class MeetingDecisionView(LoginRequiredMixin, View):
    def post(self, request, pk):
        meeting = get_object_or_404(Meeting.objects.select_related('project__group', 'group'), pk=pk)
        meeting_group = meeting.related_group
        action = request.POST.get('action', 'create')
        try:
            if action == 'create':
                responsible = GroupMember.objects.filter(
                    pk=request.POST.get('responsible_member'), group=meeting_group
                ).first() if request.POST.get('responsible_member') else None
                create_decision(
                    meeting, request.user, request.POST.get('title', ''),
                    request.POST.get('description', ''), responsible,
                    _optional_posted_date(request.POST.get('deadline')),
                )
                messages.success(request, 'La décision a été créée.')
            else:
                decision = Decision.objects.get(pk=request.POST.get('decision'), meeting=meeting)
                if action == 'status':
                    update_decision_status(decision, request.user, request.POST.get('status'))
                    messages.success(request, 'Le statut de la décision a été mis à jour.')
                elif action == 'update':
                    responsible = GroupMember.objects.filter(
                        pk=request.POST.get('responsible_member'), group=meeting_group
                    ).first() if request.POST.get('responsible_member') else None
                    update_decision(
                        decision, request.user, title=request.POST.get('title', ''),
                        description=request.POST.get('description', ''), responsible_member=responsible,
                        deadline=_optional_posted_date(request.POST.get('deadline')),
                    )
                    messages.success(request, 'La décision a été mise à jour.')
                elif action == 'delete':
                    delete_decision(decision, request.user)
                    messages.success(request, 'La décision a été supprimée.')
                else:
                    raise ValueError('Cette action n’est pas disponible.')
        except (ValueError, Decision.DoesNotExist) as exc:
            messages.error(request, str(exc) or 'La décision sélectionnée est introuvable.')
        return redirect('collaboration:meeting-detail', pk=pk)


class MeetingParticipantInviteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        meeting = get_object_or_404(Meeting.objects.select_related('project__group', 'group'), pk=pk)
        member = get_object_or_404(GroupMember, pk=request.POST.get('group_member'), group=meeting.related_group)
        try:
            invite_meeting_participant(meeting, request.user, member)
            messages.success(request, f'{member.user.get_username()} a été invité.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:meeting-detail', pk=pk)


class MeetingCancelView(LoginRequiredMixin, View):
    def post(self, request, pk):
        meeting = get_object_or_404(Meeting.objects.select_related('project__group', 'group'), pk=pk)
        try:
            update_meeting(meeting, request.user, title=meeting.title, description=meeting.description,
                agenda=meeting.agenda, date=meeting.date, start_time=meeting.start_time,
                end_time=meeting.end_time, location=meeting.location, meeting_link=meeting.meeting_link,
                status='cancelled', project=meeting.project, group=meeting.group)
            messages.success(request, 'La réunion a été annulée.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:meeting-detail', pk=pk)


class MeetingActionConversionView(LoginRequiredMixin, View):
    def post(self, request, pk, decision_pk):
        decision = get_object_or_404(Decision.objects.select_related('meeting__project__group', 'meeting__group'), pk=decision_pk, meeting_id=pk)
        try:
            task = convert_decision_to_task(decision, request.user)
            messages.success(request, 'Cette action est liée à la tâche « ' + task.title + ' ».' if decision.converted_task_id and task.pk != decision.converted_task_id else 'Action convertie en tâche.')
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('collaboration:meeting-detail', pk=pk)


class NotificationCenterView(LoginRequiredMixin, ListView):
    model = Notification
    template_name = 'collaboration/notifications/list.html'
    context_object_name = 'notifications'
    paginate_by = 25

    def get_queryset(self):
        queryset = Notification.objects.filter(recipient=self.request.user)
        category = self.request.GET.get('category', '')
        if category in dict(Notification.CATEGORY_CHOICES):
            queryset = queryset.filter(category=category)
        read_filter = self.request.GET.get('read', '')
        if read_filter == 'unread':
            queryset = queryset.filter(read_at__isnull=True)
        elif read_filter == 'read':
            queryset = queryset.filter(read_at__isnull=False)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({'categories': Notification.CATEGORY_CHOICES,
            'selected_category': self.request.GET.get('category', ''),
            'selected_read': self.request.GET.get('read', ''),
            'unread_count': Notification.objects.filter(recipient=self.request.user, read_at__isnull=True).count()})
        return context

    def post(self, request, *args, **kwargs):
        if request.POST.get('action') == 'mark_all_read':
            mark_all_notifications_read(request.user)
            messages.success(request, 'Toutes les notifications ont été marquées comme lues.')
        return redirect('collaboration:notification-list')


class NotificationReadView(LoginRequiredMixin, View):
    def post(self, request, pk):
        notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
        mark_notification_read(notification)
        return redirect(notification.related_url or 'collaboration:notification-list')
