"""
URL configuration for unisphere project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path
from collaboration import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.HomeView.as_view(), name='home'),
    path('dashboard/', views.DashboardView.as_view(), name='dashboard'),
    path('accounts/signup/', views.SignUpView.as_view(), name='signup'),
    path('accounts/login/', views.StyledLoginView.as_view(), name='login'),
    path('accounts/logout/', LogoutView.as_view(), name='logout'),
    path('groups/', views.GroupListView.as_view(), name='group-list'),
    path('groups/discover/', views.GroupDiscoveryView.as_view(), name='group-discover'),
    path('groups/my-requests/', views.MyGroupJoinRequestsView.as_view(), name='group-my-requests'),
    path('groups/review-requests/', views.GroupRequestsQueueView.as_view(), name='group-review-requests'),
    path('groups/create/', views.GroupCreateView.as_view(), name='group-create'),
    path('groups/<int:pk>/edit/', views.GroupUpdateView.as_view(), name='group-update'),
    path('groups/<int:pk>/delete/', views.GroupDeleteView.as_view(), name='group-delete'),
    path('groups/<int:pk>/', views.GroupDetailView.as_view(), name='group-detail'),
    path('groups/<int:pk>/discussions/', views.GroupDiscussionView.as_view(), name='group-discussions'),
    path('groups/<int:pk>/files/', views.GroupSharedFileListView.as_view(), name='group-files'),
    path('groups/<int:pk>/invitations/send/', views.GroupInviteView.as_view(), name='group-invite'),
    path('groups/<int:pk>/members/<int:member_pk>/<str:action>/', views.GroupMemberActionView.as_view(), name='group-member-action'),
    path('groups/<int:pk>/contract/', views.TeamContractView.as_view(), name='group-contract'),
    path('groups/<int:pk>/join/', views.GroupJoinRequestView.as_view(), name='group-join-request'),
    path('groups/<int:pk>/join-requests/<int:request_pk>/<str:decision>/', views.GroupJoinRequestReviewView.as_view(), name='group-join-review'),
    path('groups/<int:pk>/archive/<str:action>/', views.GroupArchiveView.as_view(), name='group-archive'),
    path('invitations/', views.InvitationListView.as_view(), name='invitation-list'),
    path('invitations/<int:pk>/<str:response>/', views.InvitationRespondView.as_view(), name='invitation-respond'),
    path('projects/', views.ProjectListView.as_view(), name='project-list'),
    path('projects/archived/', views.archived_project_list, name='project-archived-list'),
    path('projects/<int:pk>/', views.ProjectDetailView.as_view(), name='project-detail'),
    path('projects/<int:pk>/analytics/', views.project_analytics, name='project-analytics'),
    path('projects/<int:pk>/evaluations/', views.project_evaluations, name='project-evaluations'),
    path('projects/<int:pk>/discussions/', views.ProjectDiscussionView.as_view(), name='project-discussions'),
    path('projects/<int:pk>/files/', views.ProjectSharedFileListView.as_view(), name='project-files'),
    path('projects/<int:pk>/manage/', views.ProjectManageView.as_view(), name='project-manage'),
    path('projects/create/', views.ProjectCreateView.as_view(), name='project-create'),
    path('projects/<int:pk>/edit/', views.ProjectUpdateView.as_view(), name='project-update'),
    path('projects/<int:pk>/delete/', views.ProjectDeleteView.as_view(), name='project-delete'),
    path('projects/<int:pk>/timeline/', views.project_timeline, name='project-timeline'),
    path('projects/<int:pk>/report.csv', views.project_report, name='project-report'),
    path('analytics/team/', views.team_performance, name='team-performance'),
    path('projects/<int:pk>/archive/<str:action>/', views.project_archive_action, name='project-archive'),
    path('projects/<int:pk>/milestones/', views.project_milestone_manage, name='project-milestone-create'),
    path('projects/<int:pk>/milestones/<int:milestone_pk>/', views.project_milestone_manage, name='project-milestone-manage'),
    path('projects/<int:pk>/template/', views.project_template_create, name='project-template-create'),
    path('projects/<int:pk>/duplicate/', views.project_duplicate, name='project-duplicate'),
    path('projects/templates/<int:template_pk>/use/', views.project_create_from_template, name='project-create-from-template'),
    path('tasks/', views.TaskListView.as_view(), name='task-list'),
    path('files/', views.SharedFileListView.as_view(), name='shared-file-list'),
    path('files/upload/', views.SharedFileUploadView.as_view(), name='shared-file-upload'),
    path('files/<int:pk>/', views.SharedFileDetailView.as_view(), name='shared-file-detail'),
    path('files/<int:pk>/download/', views.SharedFileContentView.as_view(), name='shared-file-download'),
    path('files/<int:pk>/preview/', views.SharedFileContentView.as_view(preview=True), name='shared-file-preview'),
    path('files/<int:pk>/actions/', views.SharedFileActionView.as_view(), name='shared-file-action'),
    path('activity/', views.ActivityFeedView.as_view(), name='activity-feed'),
    path('notifications/', views.NotificationCenterView.as_view(), name='notification-list'),
    path('notifications/<int:pk>/read/', views.NotificationReadView.as_view(), name='notification-read'),
    path('messages/', views.DirectMessageInboxView.as_view(), name='message-inbox'),
    path('messages/<int:pk>/', views.DirectConversationView.as_view(), name='conversation-detail'),
    path('discussions/<int:pk>/<str:action>/', views.DiscussionActionView.as_view(), name='discussion-action'),
    path('tasks/<int:pk>/', views.TaskDetailView.as_view(), name='task-detail'),
    path('tasks/<int:pk>/assignments/', views.TaskAssignmentManageView.as_view(), name='task-assignments'),
    path('tasks/<int:pk>/status/', views.TaskStatusView.as_view(), name='task-status'),
    path('task-reminders/<int:pk>/read/', views.TaskReminderAcknowledgeView.as_view(), name='task-reminder-read'),
    path('tasks/<int:pk>/interactions/<str:action>/', views.TaskInteractionView.as_view(), name='task-interaction'),
    path('tasks/<int:pk>/labels/', views.TaskLabelManageView.as_view(), name='task-label-manage'),
    path('tasks/<int:pk>/attachments/', views.TaskAttachmentView.as_view(), name='task-attachments'),
    path('tasks/<int:pk>/attachments/<int:attachment_pk>/', views.TaskAttachmentView.as_view(), name='task-attachment'),
    path('tasks/create/', views.TaskCreateView.as_view(), name='task-create'),
    path('tasks/<int:pk>/edit/', views.TaskUpdateView.as_view(), name='task-update'),
    path('tasks/<int:pk>/delete/', views.TaskDeleteView.as_view(), name='task-delete'),
    path('meetings/', views.MeetingListView.as_view(), name='meeting-list'),
    path('calendar/', views.MeetingCalendarView.as_view(), name='meeting-calendar'),
    path('meetings/<int:pk>/', views.MeetingDetailView.as_view(), name='meeting-detail'),
    path('meetings/<int:pk>/attendance/', views.MeetingAttendanceResponseView.as_view(), name='meeting-attendance'),
    path('meetings/<int:pk>/cancel/', views.MeetingCancelView.as_view(), name='meeting-cancel'),
    path('meetings/<int:pk>/participants/', views.MeetingParticipantInviteView.as_view(), name='meeting-invite-participant'),
    path('meetings/<int:pk>/minutes/', views.MeetingMinutesView.as_view(), name='meeting-minutes'),
    path('meetings/<int:pk>/decisions/', views.MeetingDecisionView.as_view(), name='meeting-decisions'),
    path('meetings/<int:pk>/decisions/<int:decision_pk>/convert/', views.MeetingActionConversionView.as_view(), name='meeting-convert-action'),
    path('meetings/create/', views.MeetingCreateView.as_view(), name='meeting-create'),
    path('meetings/<int:pk>/edit/', views.MeetingUpdateView.as_view(), name='meeting-update'),
    path('meetings/<int:pk>/delete/', views.MeetingDeleteView.as_view(), name='meeting-delete'),
]
