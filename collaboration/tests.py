from datetime import timedelta
from datetime import time

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone

from collaboration.models import (
    AuditLog, ContractAcceptance, ContributionEvaluation, Group, GroupActivity, GroupInvitation, GroupJoinRequest, GroupMember, Meeting, Notification,
    MeetingAttendance, MeetingMinutes, Project, ProjectMember, ProjectRole,
    Task, TaskAssignment, TeamContract, Decision,
)
from collaboration.models import (ProjectActivity, ProjectMilestone, ProjectTemplate, TaskActivity,
    TaskAttachment, TaskComment, TaskLabel, TaskReminder, TaskAssignmentEvent, Discussion,
    DiscussionMention, DiscussionReaction, DirectConversation, DirectMessage, ConversationParticipant, SharedFile)

from collaboration.services.group_membership_service import (
    archive_group, request_group_membership, restore_group, review_join_request,
)
from collaboration.services.invitation_service import respond_to_invitation, send_invitation
from collaboration.services.member_service import add_member, change_member_role, remove_member
from collaboration.services.group_service import create_group
from collaboration.services.task_progress_service import update_task_status
from collaboration.services.task_relation_service import add_task_dependency
from collaboration.services.task_recurrence_service import generate_recurring_tasks
from collaboration.services.task_reminder_service import create_due_task_reminders
from collaboration.services.task_reminder_service import create_due_meeting_reminders
from collaboration.services.discussion_service import create_discussion
from collaboration.services.direct_message_service import get_or_create_conversation, send_direct_message
from collaboration.services.analytics_service import get_project_analytics
from collaboration.services.contribution_service import get_evaluation_summary


class AdminDashboardGroupingTests(TestCase):
    def test_collaboration_models_are_grouped_by_workflow(self):
        user_model = get_user_model()
        user_model.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="test-password",
        )
        self.client.login(username="admin", password="test-password")

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        app_list = response.context["app_list"]
        groups = app_list[:3]
        self.assertEqual(
            [group["name"] for group in groups],
            [
                "Gestion des groupes",
                "Gestion des projets et tâches",
                "Organisation et suivi",
            ],
        )
        self.assertEqual(
            {
                group["name"]: {model["object_name"] for model in group["models"]}
                for group in groups
            },
            {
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
            },
        )


class CollaborationBrowserFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='browser-user', password='test-password'
        )
        self.client.force_login(self.user)

    def test_crud_pages_render_and_create_group_project_task_and_meeting(self):
        for name in ('group-list', 'project-list', 'task-list', 'meeting-list'):
            self.assertEqual(self.client.get(reverse(f'collaboration:{name}')).status_code, 200)

        response = self.client.post(reverse('collaboration:group-create'), {
            'name': 'Browser test group', 'description': 'Temporary test group', 'max_members': 5,
        })
        self.assertEqual(response.status_code, 302)
        group = Group.objects.get(name='Browser test group')

        start = timezone.localdate() + timedelta(days=1)
        deadline = start + timedelta(days=7)
        response = self.client.post(reverse('collaboration:project-create'), {
            'group': group.pk, 'title': 'Browser test project', 'description': '',
            'start_date': start.isoformat(), 'deadline': deadline.isoformat(), 'status': 'planning',
        })
        self.assertEqual(response.status_code, 302)
        project = Project.objects.get(group=group)

        response = self.client.post(reverse('collaboration:task-create'), {
            'project': project.pk, 'title': 'Browser test task', 'description': '',
            'status': 'todo', 'priority': 'medium', 'start_date': start.isoformat(),
            'deadline': deadline.isoformat(), 'estimated_hours': '',
        })
        self.assertEqual(response.status_code, 302, getattr((response.context or {}).get('form'), 'errors', None))
        task = Task.objects.get(project=project)

        response = self.client.post(reverse('collaboration:meeting-create'), {
            'project': project.pk, 'title': 'Browser test meeting', 'description': '',
            'date': start.isoformat(), 'start_time': '10:00', 'end_time': '11:00',
            'location': '', 'meeting_link': '', 'status': 'scheduled',
        })
        self.assertEqual(response.status_code, 302)
        meeting = Meeting.objects.get(project=project)

        for name, obj in (
            ('group-detail', group), ('project-detail', project),
            ('task-detail', task), ('meeting-detail', meeting),
        ):
            response = self.client.get(reverse(f'collaboration:{name}', args=[obj.pk]))
            self.assertEqual(response.status_code, 200, name)
        # L'ancien tableau de bord renvoie vers le tableau de bord global.
        self.assertRedirects(self.client.get(reverse('collaboration:dashboard')), reverse('courses:role_home'), fetch_redirect_response=False)

        paths = (
            reverse('collaboration:group-update', args=[group.pk]), reverse('collaboration:group-delete', args=[group.pk]),
            reverse('collaboration:project-update', args=[project.pk]), reverse('collaboration:project-delete', args=[project.pk]),
            reverse('collaboration:task-update', args=[task.pk]), reverse('collaboration:task-delete', args=[task.pk]),
            reverse('collaboration:meeting-update', args=[meeting.pk]), reverse('collaboration:meeting-delete', args=[meeting.pk]),
        )
        for path in paths:
            self.assertEqual(self.client.get(path).status_code, 200, path)

        for name in ('group-list', 'project-list', 'task-list', 'meeting-list'):
            self.assertEqual(self.client.get(reverse(f'collaboration:{name}')).status_code, 200)

    def test_group_directory_detail_is_public_but_project_details_are_limited(self):
        outsider = get_user_model().objects.create_user(
            username='outside-user', password='test-password'
        )
        group = Group.objects.create(name='Private group', max_members=3)
        GroupMember.objects.create(group=group, user=self.user, role='leader')
        project = Project.objects.create(
            group=group, title='Private project', start_date=timezone.localdate(),
            deadline=timezone.localdate() + timedelta(days=5),
        )
        task = Task.objects.create(
            project=project, title='Private task', start_date=project.start_date,
            deadline=project.deadline,
        )
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[group.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('collaboration:project-detail', args=[project.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('collaboration:task-detail', args=[task.pk])).status_code, 200)
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[group.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('collaboration:project-detail', args=[project.pk])).status_code, 404)


class CollaborationWorkflowIntegrationTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.leader = self.user_model.objects.create_user(username='leader', password='test-password')
        self.invited = self.user_model.objects.create_user(username='invited', password='test-password')
        self.client.force_login(self.leader)

    def make_group(self):
        group = Group.objects.create(name='Workflow group', max_members=5)
        GroupMember.objects.create(group=group, user=self.leader, role='leader', status='active')
        return group

    def test_invitation_and_contract_acceptance(self):
        group = self.make_group()
        response = self.client.post(reverse('collaboration:group-invite', args=[group.pk]), {'invited_user': self.invited.pk})
        self.assertEqual(response.status_code, 302)
        invitation = GroupInvitation.objects.get(group=group, invited_user=self.invited)
        self.client.force_login(self.invited)
        response = self.client.post(reverse('collaboration:invitation-respond', args=[invitation.pk, 'accepted']))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(GroupMember.objects.filter(group=group, user=self.invited, status='active').exists())
        self.client.force_login(self.leader)
        response = self.client.post(reverse('collaboration:group-contract', args=[group.pk]), {'rules': 'Respect', 'objectives': 'Deliver'})
        self.assertEqual(response.status_code, 302)
        contract = TeamContract.objects.get(group=group)
        acceptance = ContractAcceptance.objects.get(contract=contract, member__user=self.invited)
        self.client.force_login(self.invited)
        self.client.post(reverse('collaboration:group-contract', args=[group.pk]), {'action': 'accept'})
        acceptance.refresh_from_db()
        self.assertTrue(acceptance.accepted)

    def test_project_task_and_meeting_actions_save_to_database(self):
        group = self.make_group()
        member = GroupMember.objects.create(group=group, user=self.invited, role='member', status='active')
        start = timezone.localdate()
        deadline = start + timedelta(days=8)
        project = Project.objects.create(group=group, title='Work', start_date=start, deadline=deadline)
        role = ProjectRole.objects.create(project=project, name='Contributeur')
        project_member = ProjectMember.objects.create(project=project, group_member=member, role=role)
        task = Task.objects.create(project=project, title='Livrable', start_date=start, deadline=deadline)
        self.client.post(reverse('collaboration:task-assignments', args=[task.pk]), {'action': 'assign', 'project_member': project_member.pk})
        self.assertTrue(TaskAssignment.objects.filter(task=task, project_member=project_member).exists())
        self.client.force_login(self.invited)
        self.client.post(reverse('collaboration:task-status', args=[task.pk]), {'status': 'in_progress'})
        task.refresh_from_db()
        self.assertEqual(task.status, 'in_progress')

        self.client.force_login(self.leader)
        meeting = Meeting.objects.create(
            project=project, title='Point équipe', date=start,
            start_time='10:00', end_time='11:00', organizer=self.leader,
        )
        attendance = MeetingAttendance.objects.create(meeting=meeting, group_member=member)
        self.client.force_login(self.invited)
        self.client.post(reverse('collaboration:meeting-attendance', args=[meeting.pk]), {'status': 'accepted'})
        attendance.refresh_from_db()
        self.assertEqual(attendance.status, 'accepted')
        response = self.client.post(reverse('collaboration:meeting-minutes', args=[meeting.pk]), {
            'discussion_summary': 'Décisions prises', 'decisions': 'Livrer', 'action_items': 'Finaliser',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(MeetingMinutes.objects.filter(meeting=meeting).exists())
        self.client.post(reverse('collaboration:meeting-decisions', args=[meeting.pk]), {
            'action': 'create', 'title': 'Choisir une date', 'description': 'À confirmer',
        })
        self.assertTrue(Decision.objects.filter(meeting=meeting, title='Choisir une date').exists())
        self.assertEqual(self.client.get(reverse('collaboration:meeting-detail', args=[meeting.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('collaboration:task-list') + '?view=kanban').status_code, 200)
        self.assertEqual(self.client.get(reverse('collaboration:invitation-list')).status_code, 200)


class AdvancedGroupManagementTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.leader = self.user_model.objects.create_user(username='group-leader', password='test-password')
        self.student = self.user_model.objects.create_user(username='student', password='test-password')
        self.other = self.user_model.objects.create_user(username='other-student', password='test-password')
        self.group = Group.objects.create(
            name='Robotics team', description='Campus robotics project', max_members=3
        )
        GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')

    def test_discovery_search_filters_and_details(self):
        self.client.force_login(self.student)
        start = timezone.localdate()
        Project.objects.create(
            group=self.group, title='Robotics prototype', start_date=start,
            deadline=start + timedelta(days=7),
        )
        response = self.client.get(reverse('collaboration:group-discover'), {
            'q': 'Campus', 'capacity': 'available', 'sort': 'name',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Robotics team')
        self.assertEqual(self.client.get(reverse('collaboration:group-discover'), {'q': 'unmatched'}).status_code, 200)
        self.assertNotContains(self.client.get(reverse('collaboration:group-discover'), {'q': 'unmatched'}), 'Robotics team')
        self.assertContains(self.client.get(reverse('collaboration:group-discover'), {'project': 'with'}), 'Robotics team')
        self.assertNotContains(self.client.get(reverse('collaboration:group-discover'), {'project': 'without'}), 'Robotics team')
        self.assertEqual(self.client.get(reverse('collaboration:group-discover'), {'status': 'invalid'}).status_code, 200)
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[self.group.pk])).status_code, 200)

    def test_duplicate_join_requests_and_request_when_group_becomes_full(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse('collaboration:group-join-request', args=[self.group.pk]), {
            'message': 'J’aime ce projet.',
        })
        self.assertEqual(response.status_code, 302)
        join_request = GroupJoinRequest.objects.get(group=self.group, user=self.student)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[self.group.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse('collaboration:group-detail', args=[self.group.pk])), 'J’aime ce projet.')
        self.assertContains(self.client.get(reverse('collaboration:group-review-requests')), 'student')
        with self.assertRaises(ValueError):
            request_group_membership(self.group, self.student)
        add_member(self.group, self.other, requester=self.leader)
        third = self.user_model.objects.create_user(username='third-student')
        add_member(self.group, third, requester=self.leader)
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, 'full')
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse('collaboration:group-discover'), {'capacity': 'full'}), 'Robotics team')
        with self.assertRaises(ValueError):
            review_join_request(join_request, self.leader, 'accepted')
        join_request.refresh_from_db()
        self.assertEqual(join_request.status, 'pending')
        with self.assertRaises(ValueError):
            review_join_request(join_request, self.other, 'rejected')
        review_join_request(join_request, self.leader, 'rejected')
        join_request.refresh_from_db()
        self.assertEqual(join_request.status, 'rejected')
        self.assertTrue(GroupActivity.objects.filter(group=self.group, event_type='join_request_rejected').exists())
        remove_member(self.group, third, self.leader)
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, 'open')
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse('collaboration:group-my-requests')), 'Refusée')

    def test_invitation_duplicates_expiration_and_wrong_recipient(self):
        invitation = send_invitation(self.group, self.student, self.leader)
        self.assertIsNotNone(invitation.expires_at)
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse('collaboration:invitation-list')), 'Expiration')
        with self.assertRaises(ValueError):
            send_invitation(self.group, self.student, self.leader)
        with self.assertRaises(ValueError):
            respond_to_invitation(invitation, self.other, 'accepted')
        invitation.expires_at = timezone.now() - timedelta(minutes=1)
        invitation.save(update_fields=['expires_at'])
        invitation = respond_to_invitation(invitation, self.student, 'accepted')
        self.assertEqual(invitation.status, 'expired')
        self.assertFalse(GroupMember.objects.filter(group=self.group, user=self.student, status='active').exists())
        self.assertTrue(GroupActivity.objects.filter(group=self.group, event_type='invitation_expired').exists())

    def test_capacity_one_group_starts_full_and_unauthorized_invite_is_rejected(self):
        one_person = create_group('Solo group', '', self.leader, max_members=1)
        self.assertEqual(one_person.status, 'full')
        self.client.force_login(self.other)
        self.client.post(reverse('collaboration:group-invite', args=[one_person.pk]), {'invited_user': self.student.pk})
        self.assertFalse(GroupInvitation.objects.filter(group=one_person).exists())
        self.assertEqual(one_person.get_active_members_count(), 1)

    def test_leadership_transfer_and_archive_restore_permissions(self):
        add_member(self.group, self.student, requester=self.leader)
        with self.assertRaises(ValueError):
            change_member_role(self.group, self.student, self.other, 'leader')
        change_member_role(self.group, self.student, self.leader, 'leader')
        self.assertTrue(GroupMember.objects.filter(group=self.group, user=self.student, role='leader', status='active').exists())
        self.assertTrue(GroupMember.objects.filter(group=self.group, user=self.leader, role='member', status='active').exists())
        self.assertTrue(GroupActivity.objects.filter(group=self.group, event_type='leadership_transferred').exists())
        with self.assertRaises(ValueError):
            archive_group(self.group, self.leader)
        archive_group(self.group, self.student)
        self.assertTrue(GroupActivity.objects.filter(group=self.group, event_type='group_archived').exists())
        self.client.force_login(self.other)
        response = self.client.get(reverse('collaboration:group-discover'))
        self.assertNotContains(response, 'Robotics team')
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[self.group.pk])).status_code, 404)
        with self.assertRaises(ValueError):
            restore_group(self.group, self.leader)
        restore_group(self.group, self.student)
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, 'open')
        self.assertIsNone(self.group.archived_at)
        self.assertTrue(GroupActivity.objects.filter(group=self.group, event_type='group_restored').exists())


class AdvancedProjectManagementTests(TestCase):
    def setUp(self):
        self.leader = get_user_model().objects.create_user(username='project-leader', password='pw')
        self.member = get_user_model().objects.create_user(username='project-member', password='pw')
        self.outsider = get_user_model().objects.create_user(username='project-outsider', password='pw')
        self.group = Group.objects.create(name='Project group', max_members=4)
        self.leader_membership = GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')
        GroupMember.objects.create(group=self.group, user=self.member, role='member', status='active')
        self.start = timezone.localdate()
        self.project = Project.objects.create(group=self.group, title='Project', start_date=self.start, deadline=self.start + timedelta(days=20))

    def test_progress_dashboard_health_and_milestone_date_validation(self):
        Task.objects.create(project=self.project, title='Done', status='completed', start_date=self.start, deadline=self.start + timedelta(days=1))
        Task.objects.create(project=self.project, title='Open', status='todo', start_date=self.start, deadline=self.start + timedelta(days=2))
        self.client.force_login(self.member)
        response = self.client.get(reverse('collaboration:project-detail', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['progress'], 50)
        self.assertEqual(response.context['task_statistics']['total'], 2)
        self.assertEqual(response.context['health'], 'on_track')
        invalid = ProjectMilestone(project=self.project, title='Invalid', start_date=self.start + timedelta(days=3), due_date=self.start + timedelta(days=2))
        with self.assertRaises(Exception):
            invalid.full_clean()

    def test_milestone_create_edit_and_gantt_navigation(self):
        self.client.force_login(self.leader)
        due = self.start + timedelta(days=5)
        response = self.client.post(reverse('collaboration:project-milestone-create', args=[self.project.pk]), {
            'title': 'Review', 'description': 'Checkpoint', 'start_date': self.start.isoformat(),
            'due_date': due.isoformat(), 'status': 'pending',
        })
        self.assertEqual(response.status_code, 302)
        milestone = ProjectMilestone.objects.get(project=self.project)
        self.assertEqual(self.client.get(reverse('collaboration:project-milestone-manage', args=[self.project.pk, milestone.pk])).status_code, 200)
        self.client.post(reverse('collaboration:project-milestone-manage', args=[self.project.pk, milestone.pk]), {
            'title': 'Review updated', 'description': '', 'start_date': self.start.isoformat(),
            'due_date': due.isoformat(), 'status': 'completed',
        })
        milestone.refresh_from_db()
        self.assertEqual(milestone.title, 'Review updated')
        timeline = self.client.get(reverse('collaboration:project-timeline', args=[self.project.pk]))
        self.assertEqual(timeline.status_code, 200)
        self.assertContains(timeline, 'Review updated')

    def test_archive_restore_permissions_and_csv_report(self):
        self.client.force_login(self.outsider)
        self.client.post(reverse('collaboration:project-archive', args=[self.project.pk, 'archive']))
        self.project.refresh_from_db()
        self.assertIsNone(self.project.archived_at)
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:project-archive', args=[self.project.pk, 'archive']))
        self.project.refresh_from_db()
        self.assertIsNotNone(self.project.archived_at)
        self.assertNotIn(self.project, list(self.client.get(reverse('collaboration:project-list')).context['object_list']))
        self.assertContains(self.client.get(reverse('collaboration:project-report', args=[self.project.pk])), 'Project')
        self.client.post(reverse('collaboration:project-archive', args=[self.project.pk, 'restore']))
        self.project.refresh_from_db()
        self.assertIsNone(self.project.archived_at)

    def test_template_use_and_project_duplicate_copy_structure_without_membership(self):
        Task.objects.create(project=self.project, title='Template task', start_date=self.start, deadline=self.start + timedelta(days=4))
        template = ProjectTemplate.objects.create(name='Reusable', created_by=self.leader, duration_days=20, structure={
            'tasks': [{'title': 'Copied task', 'description': '', 'priority': 'medium', 'start_offset': 0, 'duration': 2}],
            'milestones': [], 'roles': [{'name': 'Designer', 'description': ''}],
        })
        target = Group.objects.create(name='Target group', max_members=3)
        GroupMember.objects.create(group=target, user=self.leader, role='leader', status='active')
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:project-create-from-template', args=[template.pk]), {'group': target.pk, 'title': 'From template'})
        templated = Project.objects.get(group=target)
        self.assertEqual(templated.tasks.get().title, 'Copied task')
        second = Group.objects.create(name='Second target', max_members=3)
        GroupMember.objects.create(group=second, user=self.leader, role='leader', status='active')
        self.client.post(reverse('collaboration:project-duplicate', args=[self.project.pk]), {'group': second.pk, 'title': 'Project copy'})
        copied = Project.objects.get(group=second)
        self.assertEqual(copied.tasks.get().title, 'Template task')
        self.assertFalse(copied.members.exists())
        self.assertTrue(ProjectActivity.objects.filter(project=copied, event='created_from_copy').exists())


class AdvancedTaskManagementTests(TestCase):
    def setUp(self):
        self.leader = get_user_model().objects.create_user(username='task-leader', password='pw')
        self.member = get_user_model().objects.create_user(username='task-member', password='pw')
        self.outsider = get_user_model().objects.create_user(username='task-outsider', password='pw')
        self.group = Group.objects.create(name='Task team', max_members=4)
        self.leader_membership = GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')
        self.member_membership = GroupMember.objects.create(group=self.group, user=self.member, role='member', status='active')
        today = timezone.localdate()
        self.project = Project.objects.create(group=self.group, title='Task project', start_date=today, deadline=today + timedelta(days=30))
        self.role = ProjectRole.objects.create(project=self.project, name='Contributor')
        self.assignment_member = ProjectMember.objects.create(project=self.project, group_member=self.member_membership, role=self.role)
        self.leader_assignment = ProjectMember.objects.create(project=self.project, group_member=self.leader_membership, role=self.role)
        self.task = Task.objects.create(project=self.project, title='Main task', start_date=today, deadline=today + timedelta(days=4), estimated_hours=8)

    def test_status_transitions_permissions_blocked_dependencies_and_kanban_api(self):
        prerequisite = Task.objects.create(project=self.project, title='Prerequisite', start_date=self.task.start_date, deadline=self.task.deadline)
        self.task.depends_on.add(prerequisite)
        TaskAssignment.objects.create(task=self.task, project_member=self.assignment_member)
        self.client.force_login(self.member)
        url = reverse('collaboration:task-status', args=[self.task.pk])
        blocked = self.client.post(url, {'status': 'in_progress'}, HTTP_ACCEPT='application/json')
        self.assertEqual(blocked.status_code, 400)
        update_task_status(prerequisite, self.leader, 'in_progress')
        update_task_status(prerequisite, self.leader, 'completed')
        moved = self.client.post(url, {'status': 'in_progress'}, HTTP_ACCEPT='application/json')
        self.assertEqual(moved.status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'in_progress')
        invalid = self.client.post(url, {'status': 'todo'}, HTTP_ACCEPT='application/json')
        self.assertEqual(invalid.status_code, 200)  # in_progress -> todo is an allowed reset
        disallowed = self.client.post(url, {'status': 'completed'}, HTTP_ACCEPT='application/json')
        self.assertEqual(disallowed.status_code, 400)
        self.client.force_login(self.outsider)
        denied = self.client.post(url, {'status': 'completed'}, HTTP_ACCEPT='application/json')
        self.assertEqual(denied.status_code, 403)
        self.client.force_login(self.member)
        board = self.client.get(reverse('collaboration:task-list'), {'view': 'kanban'})
        self.assertContains(board, 'draggable="true"')

    def test_list_calendar_filters_labels_comments_subtasks_and_activity(self):
        label = TaskLabel.objects.create(project=self.project, name='Research')
        self.task.labels.add(label)
        self.client.force_login(self.member)
        listed = self.client.get(reverse('collaboration:task-list'), {'label': label.pk})
        self.assertEqual(listed.status_code, 200)
        self.assertContains(listed, 'Main task')
        calendar = self.client.get(reverse('collaboration:task-list'), {'view': 'calendar', 'label': label.pk})
        self.assertEqual(calendar.status_code, 200)
        self.assertContains(calendar, 'Main task')
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:task-interaction', args=[self.task.pk, 'subtask']), {'title': 'Child task'})
        child = self.task.subtasks.get()
        self.assertEqual(child.parent_task, self.task)
        self.client.force_login(self.member)
        self.client.post(reverse('collaboration:task-interaction', args=[self.task.pk, 'comment']), {'body': 'Please review this.'})
        comment = self.task.comments.get()
        self.client.post(reverse('collaboration:task-interaction', args=[self.task.pk, 'reply']), {'parent': comment.pk, 'body': 'Will do.'})
        self.assertEqual(comment.replies.count(), 1)
        detail = self.client.get(reverse('collaboration:task-detail', args=[self.task.pk]))
        self.assertContains(detail, 'Will do.')
        self.assertTrue(TaskActivity.objects.filter(task=self.task, action='commented').exists())

    def test_dependency_cycle_assignment_history_effort_and_workload_capacity(self):
        second = Task.objects.create(project=self.project, title='Second task', start_date=self.task.start_date, deadline=self.task.deadline)
        add_task_dependency(self.task, second, self.leader)
        with self.assertRaises(ValueError):
            add_task_dependency(second, self.task, self.leader)
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:task-assignments', args=[self.task.pk]), {'action': 'assign', 'project_member': self.assignment_member.pk})
        self.assertTrue(TaskAssignmentEvent.objects.filter(task=self.task, action='assigned').exists())
        self.assignment_member.weekly_capacity_hours = 2
        self.assignment_member.save(update_fields=['weekly_capacity_hours'])
        from collaboration.services.workload_service import get_member_workload
        workload = next(row for row in get_member_workload(self.project) if row['project_member_id'] == self.assignment_member.pk)
        self.assertEqual(workload['weekly_capacity'], 2)
        self.assertTrue(workload['overloaded'])
        self.task.actual_hours = 6
        self.task.save(update_fields=['actual_hours'])
        self.assertEqual(float(self.task.actual_hours), 6)

    def test_recurring_generation_and_reminders_are_idempotent(self):
        self.task.recurrence = 'daily'
        self.task.recurrence_end = timezone.localdate() + timedelta(days=5)
        self.task.save(update_fields=['recurrence', 'recurrence_end'])
        first = generate_recurring_tasks(today=timezone.localdate(), horizon_days=10)
        second = generate_recurring_tasks(today=timezone.localdate(), horizon_days=10)
        self.assertEqual(len(first), 5)
        self.assertEqual(second, [])
        self.assertEqual(self.task.recurrence_instances.count(), 5)
        TaskAssignment.objects.create(task=self.task, project_member=self.assignment_member)
        reminders_first = create_due_task_reminders(today=self.task.deadline - timedelta(days=1), days_ahead=2)
        reminders_second = create_due_task_reminders(today=self.task.deadline - timedelta(days=1), days_ahead=2)
        self.assertGreaterEqual(len(reminders_first), 1)
        self.assertEqual(reminders_second, [])
        self.assertEqual(TaskReminder.objects.filter(task=self.task, recipient=self.member).count(), 1)


class AdvancedTeamCollaborationTests(TestCase):
    def setUp(self):
        self.leader = get_user_model().objects.create_user(username='collab-leader', password='pw')
        self.member = get_user_model().objects.create_user(username='collab-member', password='pw')
        self.outsider = get_user_model().objects.create_user(username='collab-outsider', password='pw')
        self.group = Group.objects.create(name='Collaboration group', max_members=4)
        GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')
        self.member_link = GroupMember.objects.create(group=self.group, user=self.member, role='member', status='active')
        today = timezone.localdate()
        self.project = Project.objects.create(group=self.group, title='Collaboration project', start_date=today, deadline=today + timedelta(days=14))
        role = ProjectRole.objects.create(project=self.project, name='Teammate')
        ProjectMember.objects.create(project=self.project, group_member=self.member_link, role=role)

    def test_group_discussion_replies_edits_deletes_pin_reactions_mentions_and_access(self):
        self.client.force_login(self.member)
        url = reverse('collaboration:group-discussions', args=[self.group.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'body': 'Welcome @collab-leader'})
        post = Discussion.objects.get(group=self.group, parent__isnull=True)
        self.assertTrue(DiscussionMention.objects.filter(discussion=post, user=self.leader).exists())
        self.client.post(reverse('collaboration:discussion-action', args=[post.pk, 'reply']), {'body': 'Thanks'})
        self.assertEqual(post.replies.count(), 1)
        self.client.post(reverse('collaboration:discussion-action', args=[post.pk, 'react']), {'reaction': '👍'})
        self.assertTrue(DiscussionReaction.objects.filter(discussion=post, user=self.member, reaction='👍').exists())
        self.client.post(reverse('collaboration:discussion-action', args=[post.pk, 'react']), {'reaction': '👍'})
        self.assertFalse(DiscussionReaction.objects.filter(discussion=post).exists())
        self.client.post(reverse('collaboration:discussion-action', args=[post.pk, 'edit']), {'body': 'Updated @collab-leader'})
        post.refresh_from_db()
        self.assertIn('Updated', post.body)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(reverse('collaboration:discussion-action', args=[post.pk, 'delete'])).status_code, 404)
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:discussion-action', args=[post.pk, 'pin']))
        post.refresh_from_db()
        self.assertTrue(post.is_pinned)
        self.client.force_login(self.member)
        self.client.post(reverse('collaboration:discussion-action', args=[post.pk, 'delete']))
        self.assertFalse(Discussion.objects.filter(pk=post.pk).exists())

    def test_project_discussion_checks_project_membership(self):
        self.client.force_login(self.member)
        url = reverse('collaboration:project-discussions', args=[self.project.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'body': 'Project update'})
        self.assertTrue(Discussion.objects.filter(project=self.project).exists())
        outsider_membership = GroupMember.objects.create(group=self.group, user=self.outsider, role='member', status='active')
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(url).status_code, 404)
        with self.assertRaises(ValueError):
            create_discussion(self.outsider, 'No access', project=self.project)

    def test_private_messages_access_read_status_and_activity_filters(self):
        conversation = get_or_create_conversation(self.leader, self.member)
        send_direct_message(self.leader, conversation, 'Private hello')
        self.client.force_login(self.member)
        inbox = self.client.get(reverse('collaboration:message-inbox'))
        self.assertContains(inbox, '1 non lu(s)')
        response = self.client.get(reverse('collaboration:conversation-detail', args=[conversation.pk]))
        self.assertContains(response, 'Private hello')
        self.assertIsNotNone(ConversationParticipant.objects.get(conversation=conversation, user=self.member).last_read_at)
        self.client.post(reverse('collaboration:conversation-detail', args=[conversation.pk]), {'body': 'Reply'})
        self.assertEqual(conversation.messages.count(), 2)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('collaboration:conversation-detail', args=[conversation.pk])).status_code, 404)
        # Hors groupe et d'une autre classe : pas de message direct.
        from courses.roles import get_profile
        outsider_profile = get_profile(self.outsider)
        outsider_profile.academic_level = '2A'
        outsider_profile.save(update_fields=['academic_level'])
        with self.assertRaises(ValueError):
            get_or_create_conversation(self.leader, self.outsider)
        # Même classe (« Mes collègues ») : l'échange de cours est permis.
        outsider_profile.academic_level = get_profile(self.leader).academic_level
        outsider_profile.save(update_fields=['academic_level'])
        self.assertIsNotNone(get_or_create_conversation(self.leader, self.outsider))
        feed = self.client.get(reverse('collaboration:activity-feed'))
        self.assertEqual(feed.status_code, 200)
        self.client.force_login(self.leader)
        create_discussion(self.leader, 'Activity feed post', group=self.group)
        filtered = self.client.get(reverse('collaboration:activity-feed'), {'type': 'discussion'})
        self.assertContains(filtered, 'Activity feed post')
        self.assertNotContains(filtered, 'member_joined')

    def test_meeting_and_decision_changes_appear_in_their_activity_filters(self):
        from collaboration.services.meeting_service import create_meeting
        from collaboration.services.decision_service import create_decision, update_decision_status
        meeting = create_meeting(self.project, self.leader, 'Planning meeting', '',
            timezone.localdate() + timedelta(days=1), time(10), time(11))
        decision = create_decision(meeting, self.leader, 'Choose a design')
        update_decision_status(decision, self.leader, 'in_progress')
        self.client.force_login(self.leader)
        meeting_feed = self.client.get(reverse('collaboration:activity-feed'), {'type': 'meeting'})
        decision_feed = self.client.get(reverse('collaboration:activity-feed'), {'type': 'decision'})
        self.assertContains(meeting_feed, 'Planning meeting')
        self.assertContains(decision_feed, 'Choose a design')


class ProjectAnalyticsAndEvaluationTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.leader = user_model.objects.create_user(username='analytics-leader', password='pw')
        self.member = user_model.objects.create_user(username='analytics-member', password='pw')
        self.other_member = user_model.objects.create_user(username='analytics-other', password='pw')
        self.group_only_user = user_model.objects.create_user(username='analytics-group-only', password='pw')
        self.outsider = user_model.objects.create_user(username='analytics-outsider', password='pw')
        self.group = Group.objects.create(name='Analytics group', max_members=5)
        self.leader_link = GroupMember.objects.create(group=self.group, user=self.leader, role='leader')
        self.member_link = GroupMember.objects.create(group=self.group, user=self.member)
        self.other_member_link = GroupMember.objects.create(group=self.group, user=self.other_member)
        GroupMember.objects.create(group=self.group, user=self.group_only_user)
        today = timezone.localdate()
        self.today = today
        self.project = Project.objects.create(
            group=self.group, title='Analytics project',
            start_date=today - timedelta(days=7), deadline=today + timedelta(days=30),
        )
        self.role = ProjectRole.objects.create(project=self.project, name='Contributor')
        self.leader_project_member = ProjectMember.objects.create(
            project=self.project, group_member=self.leader_link, role=self.role,
        )
        self.member_project_member = ProjectMember.objects.create(
            project=self.project, group_member=self.member_link, role=self.role,
        )
        self.other_project_member = ProjectMember.objects.create(
            project=self.project, group_member=self.other_member_link, role=self.role,
        )
        self.completed_task = Task.objects.create(
            project=self.project, title='Completed task', status='completed',
            start_date=today - timedelta(days=4), deadline=today - timedelta(days=1),
            estimated_hours=3, actual_hours=4,
        )
        self.overdue_task = Task.objects.create(
            project=self.project, title='Overdue task', status='in_progress',
            start_date=today - timedelta(days=3), deadline=today - timedelta(days=1),
            estimated_hours=2, actual_hours=1,
        )
        self.upcoming_task = Task.objects.create(
            project=self.project, title='Upcoming task', status='todo',
            start_date=today, deadline=today + timedelta(days=2),
            estimated_hours=5,
        )
        TaskAssignment.objects.create(task=self.completed_task, project_member=self.member_project_member)
        TaskAssignment.objects.create(task=self.overdue_task, project_member=self.member_project_member)
        TaskAssignment.objects.create(task=self.overdue_task, project_member=self.other_project_member)
        TaskAssignment.objects.create(task=self.upcoming_task, project_member=self.other_project_member)
        ProjectMilestone.objects.create(
            project=self.project, title='Finished milestone',
            start_date=today - timedelta(days=5), due_date=today - timedelta(days=2),
            status='completed',
        )
        ProjectMilestone.objects.create(
            project=self.project, title='Next milestone',
            start_date=today, due_date=today + timedelta(days=4),
        )

    def test_project_analytics_uses_project_task_milestone_and_activity_records(self):
        analytics = get_project_analytics(self.project)
        self.assertEqual(analytics['task_totals']['total'], 3)
        self.assertEqual(analytics['task_totals']['completed'], 1)
        self.assertEqual(analytics['task_totals']['overdue'], 1)
        self.assertEqual(analytics['task_totals']['progress'], 33.33)
        self.assertEqual(analytics['milestone_totals']['total'], 2)
        self.assertEqual(analytics['milestone_totals']['progress'], 50)
        self.assertIn('Upcoming task', [item['title'] for item in analytics['upcoming_deadlines']])
        self.assertIn('Next milestone', [item['title'] for item in analytics['upcoming_deadlines']])

        ProjectActivity.objects.create(
            project=self.project, actor=self.member, event='updated', description='Project update'
        )
        TaskActivity.objects.create(
            task=self.completed_task, task_title=self.completed_task.title,
            actor=self.member, action='status_changed', description='Task completed',
        )
        analytics = get_project_analytics(self.project)
        self.assertEqual(len(analytics['activity_labels']), 6)
        self.assertEqual(analytics['activity_values'][-1], 2)
        self.client.force_login(self.member)
        response = self.client.get(reverse('collaboration:project-analytics', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Tâches par statut')

    def test_team_performance_date_project_filters_and_hours_are_aggregated_once(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse('collaboration:team-performance'), {
            'project': self.project.pk,
            'start_date': (self.today - timedelta(days=2)).isoformat(),
            'end_date': (self.today - timedelta(days=1)).isoformat(),
        })
        self.assertEqual(response.status_code, 200)
        rows = {row.group_member.user_id: row for row in response.context['members']}
        self.assertEqual(rows[self.member.pk].tasks_assigned, 2)
        self.assertEqual(rows[self.member.pk].tasks_completed, 1)
        self.assertEqual(rows[self.member.pk].tasks_overdue, 1)
        self.assertEqual(rows[self.other_member.pk].tasks_overdue, 1)
        self.assertEqual(float(response.context['hour_totals']['estimated']), 5)
        self.assertEqual(float(response.context['hour_totals']['actual']), 5)
        self.assertTrue(response.context['has_time_tracking'])

        upcoming = self.client.get(reverse('collaboration:team-performance'), {
            'group': self.group.pk, 'project': self.project.pk,
            'start_date': self.today.isoformat(),
        })
        self.assertEqual(upcoming.status_code, 200)
        self.assertFalse(upcoming.context['has_time_tracking'])
        self.assertEqual(upcoming.context['hour_totals']['tracked_tasks'], 0)

    def test_peer_evaluation_submission_duplicate_prevention_and_permissions(self):
        url = reverse('collaboration:project-evaluations', args=[self.project.pk])
        payload = {
            'project_member': self.other_project_member.pk,
            'collaboration_score': '3', 'communication_score': '4',
            'reliability_score': '5', 'participation_score': '2',
            'work_quality_score': '4', 'feedback': 'Helpful peer feedback',
        }
        self.client.force_login(self.member)
        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ContributionEvaluation.objects.count(), 1)
        evaluation = ContributionEvaluation.objects.get()
        self.assertEqual(evaluation.overall_score, 3.6)
        self.assertEqual(evaluation.evaluated_by, self.member)

        duplicate = self.client.post(url, payload)
        self.assertEqual(duplicate.status_code, 200)
        self.assertContains(duplicate, 'déjà soumis')
        self.assertEqual(ContributionEvaluation.objects.count(), 1)

        self.client.force_login(self.other_member)
        self.client.post(url, {
            **payload, 'project_member': self.member_project_member.pk,
        })
        summary = get_evaluation_summary(self.project)
        self.assertEqual(summary['submitted'], 2)
        self.assertEqual(summary['expected'], 6)
        self.assertEqual(summary['pending'], 4)
        self.assertEqual(summary['team_overall'], 3.6)
        reviewed = next(row for row in summary['members'] if row['member'] == self.other_project_member)
        self.assertEqual(reviewed['submitted'], 1)
        self.assertEqual(reviewed['pending'], 1)

        self.client.force_login(self.group_only_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.get(reverse('collaboration:project-analytics', args=[self.project.pk])).status_code, 404
        )


class MeetingCalendarAndConversionTests(TestCase):
    def setUp(self):
        self.leader = get_user_model().objects.create_user(username='meeting-leader', password='pw')
        self.member = get_user_model().objects.create_user(username='meeting-member', password='pw')
        self.outsider = get_user_model().objects.create_user(username='meeting-outsider', password='pw')
        self.group = Group.objects.create(name='Meeting team', max_members=4)
        self.leader_membership = GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')
        self.member_membership = GroupMember.objects.create(group=self.group, user=self.member, role='member', status='active')
        self.today = timezone.localdate()
        self.project = Project.objects.create(group=self.group, title='Meeting project', start_date=self.today, deadline=self.today + timedelta(days=30))
        self.role = ProjectRole.objects.create(project=self.project, name='Contributor')
        self.member_assignment = ProjectMember.objects.create(project=self.project, group_member=self.member_membership, role=self.role)

    def test_group_meeting_creation_invitation_attendance_and_cancel(self):
        from collaboration.services.meeting_service import create_meeting
        meeting = create_meeting(None, self.leader, 'Group sync', '', self.today + timedelta(days=2),
            timezone.datetime.min.time().replace(hour=10), timezone.datetime.min.time().replace(hour=11), group=self.group, agenda='Updates')
        self.assertEqual(meeting.group_id, self.group.pk)
        self.assertEqual(meeting.agenda, 'Updates')
        self.client.force_login(self.outsider)
        self.client.post(reverse('collaboration:meeting-invite-participant', args=[meeting.pk]), {'group_member': self.member_membership.pk})
        self.assertFalse(MeetingAttendance.objects.filter(meeting=meeting, group_member=self.member_membership).exists())
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(reverse('collaboration:meeting-invite-participant', args=[meeting.pk]), {'group_member': self.member_membership.pk}).status_code, 302)
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(reverse('collaboration:meeting-attendance', args=[meeting.pk]), {'status': 'accepted'}).status_code, 302)
        self.assertEqual(MeetingAttendance.objects.get(meeting=meeting, group_member=self.member_membership).status, 'accepted')
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:meeting-cancel', args=[meeting.pk]))
        meeting.refresh_from_db()
        self.assertEqual(meeting.status, 'cancelled')

    def test_calendar_includes_filtered_meetings_tasks_and_milestones(self):
        from collaboration.services.meeting_service import create_meeting
        meeting = create_meeting(self.project, self.leader, 'Calendar sync', '', self.today + timedelta(days=3),
            timezone.datetime.min.time().replace(hour=10), timezone.datetime.min.time().replace(hour=11))
        task = Task.objects.create(project=self.project, title='Calendar task', start_date=self.today, deadline=self.today + timedelta(days=3))
        milestone = ProjectMilestone.objects.create(project=self.project, title='Calendar milestone', start_date=self.today, due_date=self.today + timedelta(days=3))
        self.client.force_login(self.member)
        response = self.client.get(reverse('collaboration:meeting-calendar'), {'view': 'week', 'date': (self.today + timedelta(days=3)).isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, meeting.title)
        self.assertContains(response, task.title)
        self.assertContains(response, milestone.title)
        filtered = self.client.get(reverse('collaboration:meeting-calendar'), {'view': 'week', 'date': (self.today + timedelta(days=3)).isoformat(), 'type': 'meeting'})
        self.assertContains(filtered, meeting.title)
        self.assertNotContains(filtered, task.title)

    def test_action_item_conversion_is_authorized_and_idempotent(self):
        from collaboration.services.meeting_service import create_meeting
        meeting = create_meeting(self.project, self.leader, 'Planning', '', self.today + timedelta(days=2),
            timezone.datetime.min.time().replace(hour=10), timezone.datetime.min.time().replace(hour=11))
        decision = Decision.objects.create(meeting=meeting, title='Prepare draft', description='First version', responsible_member=self.member_membership, deadline=self.today + timedelta(days=5))
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(reverse('collaboration:meeting-convert-action', args=[meeting.pk, decision.pk])).status_code, 302)
        self.assertFalse(Task.objects.filter(title='Prepare draft').exists())
        self.client.force_login(self.leader)
        url = reverse('collaboration:meeting-convert-action', args=[meeting.pk, decision.pk])
        self.client.post(url)
        decision.refresh_from_db()
        task = decision.converted_task
        self.client.post(url)
        self.assertEqual(Task.objects.filter(source_meeting=meeting, title='Prepare draft').count(), 1)
        self.assertEqual(TaskAssignment.objects.filter(task=task).count(), 1)
        self.assertEqual(task.source_meeting_id, meeting.pk)


class NotificationWorkflowTests(TestCase):
    def setUp(self):
        self.leader = get_user_model().objects.create_user(username='notify-leader', password='pw')
        self.member = get_user_model().objects.create_user(username='notify-member', password='pw')
        self.outsider = get_user_model().objects.create_user(username='notify-outsider', password='pw')
        self.group = Group.objects.create(name='Notification group', max_members=5)
        self.leader_membership = GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')
        self.member_membership = GroupMember.objects.create(group=self.group, user=self.member, role='member', status='active')
        self.today = timezone.localdate()
        self.project = Project.objects.create(group=self.group, title='Notification project', start_date=self.today, deadline=self.today + timedelta(days=30))
        self.role = ProjectRole.objects.create(project=self.project, name='Contributor')
        self.member_project_role = ProjectMember.objects.create(project=self.project, group_member=self.member_membership, role=self.role)

    def test_event_triggers_notify_recipients_once(self):
        from collaboration.services.task_assignment_service import assign_task
        from collaboration.services.meeting_service import create_meeting, invite_meeting_participant
        from collaboration.services.decision_service import create_decision
        from collaboration.services.discussion_service import create_discussion
        task = Task.objects.create(project=self.project, title='Assigned notification task', start_date=self.today,
            deadline=self.today + timedelta(days=3))
        assign_task(task, self.member_project_role, self.leader)
        assign_notices = Notification.objects.filter(recipient=self.member, category='task')
        self.assertEqual(assign_notices.count(), 1)
        meeting = create_meeting(self.project, self.leader, 'Notification meeting', '', self.today + timedelta(days=2), time(10), time(11))
        invite_meeting_participant(meeting, self.leader, self.member_membership)
        self.assertTrue(Notification.objects.filter(recipient=self.member, category='meeting', event_key__startswith='meeting-invitation').exists())
        create_decision(meeting, self.leader, 'Review proposal')
        self.assertEqual(Notification.objects.filter(recipient=self.member, category='decision').count(), 1)
        create_discussion(self.leader, 'Hello @notify-member', group=self.group)
        self.assertTrue(Notification.objects.filter(recipient=self.member, category='mention').exists())
        self.assertEqual(Notification.objects.filter(recipient=self.member, event_key=f'task-assignment:{task.assignments.get().pk}').count(), 1)

    def test_group_join_contract_and_invitation_notifications(self):
        request_group_membership(self.group, self.outsider, 'Please add me')
        self.assertTrue(Notification.objects.filter(recipient=self.leader, category='group', event_key__startswith='join-request:').exists())
        invitation = send_invitation(self.group, get_user_model().objects.create_user(username='invitee', password='pw'), self.leader)
        self.assertTrue(Notification.objects.filter(recipient=invitation.invited_user, category='group',
            content_type=ContentType.objects.get_for_model(invitation), object_id=invitation.pk).exists())
        from collaboration.services.contract_service import create_contract
        contract = create_contract(self.group, self.leader, 'Rules', 'Objectives')
        self.assertTrue(Notification.objects.filter(recipient=self.member, category='contract',
            content_type=ContentType.objects.get_for_model(contract), object_id=contract.pk).exists())

    def test_deadline_and_meeting_automation_is_idempotent(self):
        due_task = Task.objects.create(project=self.project, title='Soon task', start_date=self.today,
            deadline=self.today + timedelta(days=1))
        TaskAssignment.objects.create(task=due_task, project_member=self.member_project_role)
        old_task = Task.objects.create(project=self.project, title='Overdue task', start_date=self.today - timedelta(days=5),
            deadline=self.today - timedelta(days=1))
        TaskAssignment.objects.create(task=old_task, project_member=self.member_project_role)
        first = create_due_task_reminders(today=self.today, days_ahead=2)
        second = create_due_task_reminders(today=self.today, days_ahead=2)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)
        self.assertTrue(Notification.objects.filter(recipient=self.member, title__contains='Overdue task').exists())
        target = timezone.localtime(timezone.now() + timedelta(hours=2))
        meeting = Meeting.objects.create(group=self.group, title='Upcoming reminder', date=target.date(),
            start_time=target.time().replace(tzinfo=None), end_time=(target + timedelta(minutes=30)).time().replace(tzinfo=None),
            status='scheduled', organizer=self.leader)
        MeetingAttendance.objects.create(meeting=meeting, group_member=self.member_membership)
        self.assertEqual(len(create_due_meeting_reminders(now=timezone.now())), 1)
        self.assertEqual(len(create_due_meeting_reminders(now=timezone.now())), 0)

    def test_notification_center_filter_read_and_ownership(self):
        from collaboration.services.task_assignment_service import assign_task
        task = Task.objects.create(project=self.project, title='Private notice', start_date=self.today,
            deadline=self.today + timedelta(days=2))
        assignment = assign_task(task, self.member_project_role, self.leader)
        notification = Notification.objects.get(recipient=self.member, event_key=f'task-assignment:{assignment.pk}')
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(reverse('collaboration:notification-read', args=[notification.pk])).status_code, 404)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse('collaboration:notification-list'), {'category': 'task'}).status_code, 200)
        self.client.post(reverse('collaboration:notification-read', args=[notification.pk]))
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)
        self.client.post(reverse('collaboration:notification-list'), {'action': 'mark_all_read'})
        self.assertEqual(Notification.objects.filter(recipient=self.member, read_at__isnull=True).count(), 0)


class SharedFileWorkflowTests(TestCase):
    def setUp(self):
        import tempfile
        self.media_dir = tempfile.TemporaryDirectory()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        self.media_override.enable()
        self.leader = get_user_model().objects.create_user(username='files-leader', password='pw')
        self.member = get_user_model().objects.create_user(username='files-member', password='pw')
        self.outsider = get_user_model().objects.create_user(username='files-outsider', password='pw')
        self.group = Group.objects.create(name='Files group', max_members=5)
        self.leader_membership = GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')
        self.member_membership = GroupMember.objects.create(group=self.group, user=self.member, role='member', status='active')
        today = timezone.localdate()
        self.project = Project.objects.create(group=self.group, title='Files project', start_date=today, deadline=today + timedelta(days=20))
        role = ProjectRole.objects.create(project=self.project, name='Member')
        ProjectMember.objects.create(project=self.project, group_member=self.member_membership, role=role)

    def tearDown(self):
        self.media_override.disable()
        self.media_dir.cleanup()

    @staticmethod
    def upload(name='brief.txt', content=b'file contents', **fields):
        payload = {'visibility': 'group', 'file': SimpleUploadedFile(name, content, content_type='text/plain')}
        payload.update(fields)
        return payload

    def test_upload_download_rename_soft_delete_and_restore(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse('collaboration:shared-file-upload'), self.upload(group=self.group.pk))
        self.assertEqual(response.status_code, 302)
        shared_file = SharedFile.objects.get()
        self.client.force_login(self.member)
        download = self.client.get(reverse('collaboration:shared-file-download', args=[shared_file.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertIn(b'file contents', b''.join(download.streaming_content))
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('collaboration:shared-file-download', args=[shared_file.pk])).status_code, 404)
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:shared-file-action', args=[shared_file.pk]), {'action': 'rename', 'name': 'renamed.txt'})
        shared_file.refresh_from_db()
        self.assertEqual(shared_file.original_name, 'renamed.txt')
        self.client.post(reverse('collaboration:shared-file-action', args=[shared_file.pk]), {'action': 'delete'})
        shared_file.refresh_from_db()
        self.assertIsNotNone(shared_file.deleted_at)
        self.assertEqual(self.client.get(reverse('collaboration:shared-file-download', args=[shared_file.pk])).status_code, 404)
        self.client.post(reverse('collaboration:shared-file-action', args=[shared_file.pk]), {'action': 'restore'})
        shared_file.refresh_from_db()
        self.assertIsNone(shared_file.deleted_at)

    def test_visibility_scope_search_filter_sort_and_preview(self):
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:shared-file-upload'), self.upload('group.png', b'png', group=self.group.pk))
        group_file = SharedFile.objects.get()
        self.client.post(reverse('collaboration:shared-file-upload'), self.upload('project.pdf', b'%PDF', project=self.project.pk, visibility='project'))
        project_file = SharedFile.objects.get(original_name='project.pdf')
        self.client.post(reverse('collaboration:shared-file-upload'), self.upload('private.txt', b'secret', group=self.group.pk, visibility='private'))
        private_file = SharedFile.objects.get(original_name='private.txt')
        self.client.force_login(self.member)
        self.assertContains(self.client.get(reverse('collaboration:group-files', args=[self.group.pk])), 'group.png')
        self.assertContains(self.client.get(reverse('collaboration:project-files', args=[self.project.pk])), 'project.pdf')
        self.assertEqual(self.client.get(reverse('collaboration:shared-file-download', args=[private_file.pk])).status_code, 404)
        response = self.client.get(reverse('collaboration:shared-file-download', args=[project_file.pk]))
        self.assertEqual(response.status_code, 200)
        response.close()  # libère le fichier (sinon Windows refuse de supprimer le dossier temporaire)
        response = self.client.get(reverse('collaboration:shared-file-preview', args=[group_file.pk]))
        self.assertEqual(response.status_code, 200)
        response.close()  # libère le fichier (sinon Windows refuse de supprimer le dossier temporaire)
        self.assertContains(self.client.get(reverse('collaboration:shared-file-list'), {'q': 'group', 'type': 'png', 'sort': 'name'}), 'group.png')
        self.assertEqual(self.client.post(reverse('collaboration:shared-file-action', args=[group_file.pk]),
            {'action': 'rename', 'name': 'stolen.png'}).status_code, 404)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('collaboration:project-files', args=[self.project.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('collaboration:shared-file-download', args=[project_file.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('collaboration:shared-file-action', args=[group_file.pk]),
            {'action': 'delete'}).status_code, 404)

    def test_removed_owner_loses_access_to_group_file(self):
        self.client.force_login(self.member)
        self.client.post(
            reverse('collaboration:shared-file-upload'),
            self.upload('member-file.txt', b'private team data', group=self.group.pk),
        )
        group_file = SharedFile.objects.get(original_name='member-file.txt')
        self.client.post(
            reverse('collaboration:shared-file-upload'),
            self.upload('project-member-file.txt', b'project data', project=self.project.pk, visibility='project'),
        )
        project_file = SharedFile.objects.get(original_name='project-member-file.txt')
        ProjectMember.objects.filter(project=self.project, group_member=self.member_membership).delete()
        self.member_membership.status = 'left'
        self.member_membership.save(update_fields=['status'])

        for shared_file in (group_file, project_file):
            self.assertEqual(
                self.client.get(reverse('collaboration:shared-file-download', args=[shared_file.pk])).status_code,
                404,
            )
            self.assertEqual(
                self.client.get(reverse('collaboration:shared-file-detail', args=[shared_file.pk])).status_code,
                404,
            )
            self.assertEqual(
                self.client.post(reverse('collaboration:shared-file-action', args=[shared_file.pk]), {'action': 'delete'}).status_code,
                404,
            )

    def test_invalid_file_type_and_oversized_upload_are_rejected(self):
        self.client.force_login(self.leader)
        bad_type = self.client.post(reverse('collaboration:shared-file-upload'), self.upload('malware.exe', b'bad', group=self.group.pk))
        self.assertEqual(bad_type.status_code, 200)
        self.assertFalse(SharedFile.objects.exists())
        oversized = SimpleUploadedFile('large.pdf', b'x' * (SharedFile.MAX_SIZE + 1), content_type='application/pdf')
        response = self.client.post(reverse('collaboration:shared-file-upload'), {'group': self.group.pk, 'visibility': 'group', 'file': oversized})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(SharedFile.objects.exists())


class MeetingPermissionRegressionTests(TestCase):
    def setUp(self):
        self.organizer = get_user_model().objects.create_user(username='former-organizer', password='pw')
        self.target_member = get_user_model().objects.create_user(username='target-member', password='pw')
        self.group = Group.objects.create(name='Meeting permissions', max_members=5)
        self.membership = GroupMember.objects.create(
            group=self.group, user=self.organizer, role='member', status='active'
        )
        self.target_membership = GroupMember.objects.create(
            group=self.group, user=self.target_member, role='member', status='active'
        )
        self.meeting = Meeting.objects.create(
            group=self.group, title='Restricted meeting', date=timezone.localdate(),
            start_time=time(10), end_time=time(11), organizer=self.organizer,
        )
        self.minutes = MeetingMinutes.objects.create(
            meeting=self.meeting, discussion_summary='Summary', created_by=self.organizer,
        )
        self.decision = Decision.objects.create(
            meeting=self.meeting, title='Restricted decision', created_by=self.organizer,
        )

    def test_removed_organizer_cannot_manage_meeting_minutes_or_decisions(self):
        self.membership.status = 'left'
        self.membership.save(update_fields=['status'])
        self.client.force_login(self.organizer)

        self.assertEqual(
            self.client.get(reverse('collaboration:meeting-update', args=[self.meeting.pk])).status_code,
            404,
        )
        self.client.post(reverse('collaboration:meeting-minutes', args=[self.meeting.pk]), {'action': 'delete'})
        self.assertTrue(MeetingMinutes.objects.filter(pk=self.minutes.pk).exists())
        self.client.post(reverse('collaboration:meeting-decisions', args=[self.meeting.pk]), {
            'action': 'delete', 'decision': self.decision.pk,
        })
        self.assertTrue(Decision.objects.filter(pk=self.decision.pk).exists())
        self.client.post(reverse('collaboration:meeting-decisions', args=[self.meeting.pk]), {
            'action': 'update', 'decision': self.decision.pk, 'title': 'Changed',
        })
        self.decision.refresh_from_db()
        self.assertEqual(self.decision.title, 'Restricted decision')
        self.client.post(reverse('collaboration:meeting-invite-participant', args=[self.meeting.pk]), {
            'group_member': self.target_membership.pk,
        })
        self.assertFalse(MeetingAttendance.objects.filter(
            meeting=self.meeting, group_member=self.target_membership
        ).exists())

    def test_active_nonleader_organizer_cannot_move_meeting_between_scopes(self):
        from collaboration.services.meeting_service import update_meeting

        destination = Group.objects.create(name='Destination group', max_members=5)
        GroupMember.objects.create(
            group=destination, user=self.organizer, role='member', status='active'
        )

        with self.assertRaisesMessage(ValueError, 'Seul le leader peut déplacer'):
            update_meeting(
                self.meeting, self.organizer, title=self.meeting.title,
                description=self.meeting.description, date=self.meeting.date,
                start_time=self.meeting.start_time, end_time=self.meeting.end_time,
                group=destination,
            )
        self.meeting.refresh_from_db()
        self.assertEqual(self.meeting.group_id, self.group.pk)

    def test_active_minutes_author_can_delete_and_removal_is_recorded(self):
        from collaboration.services.meeting_minutes_service import delete_meeting_minutes

        minutes_pk = self.minutes.pk
        delete_meeting_minutes(self.minutes, self.organizer)

        self.assertFalse(MeetingMinutes.objects.filter(pk=minutes_pk).exists())
        self.assertTrue(GroupActivity.objects.filter(
            group=self.group, description__contains='Compte rendu supprimé'
        ).exists())
        audit = AuditLog.objects.get(action='minutes_deleted', object_id=minutes_pk)
        self.assertEqual(audit.actor, self.organizer)
        self.assertEqual(audit.group, self.group)
        self.assertEqual(audit.previous_value, {'deleted': False})
        self.assertEqual(audit.new_value, {'deleted': True})


class AuditLogTests(TestCase):
    def setUp(self):
        self.leader = get_user_model().objects.create_user(username='audit-leader', password='pw')
        self.member = get_user_model().objects.create_user(username='audit-member', password='pw')
        self.group = Group.objects.create(name='Audit group', max_members=5)
        GroupMember.objects.create(group=self.group, user=self.leader, role='leader', status='active')
        self.member_membership = GroupMember.objects.create(
            group=self.group, user=self.member, role='member', status='active'
        )
        today = timezone.localdate()
        self.project = Project.objects.create(
            group=self.group, title='Audited project', start_date=today,
            deadline=today + timedelta(days=14),
        )
        role = ProjectRole.objects.create(project=self.project, name='Contributor')
        self.project_member = ProjectMember.objects.create(
            project=self.project, group_member=self.member_membership, role=role
        )
        self.task = Task.objects.create(
            project=self.project, title='Audited task', start_date=today,
            deadline=today + timedelta(days=5),
        )

    def test_assignment_deadline_and_role_changes_are_audited_and_scoped(self):
        from collaboration.services.member_service import change_member_role
        from collaboration.services.task_assignment_service import assign_task
        from collaboration.services.task_update_service import update_task

        assign_task(self.task, self.project_member, self.leader)
        updated_deadline = self.task.deadline + timedelta(days=2)
        update_task(self.task, self.leader, deadline=updated_deadline)
        change_member_role(self.group, self.member, self.leader, 'leader')

        assignment_audit = AuditLog.objects.get(action='task_assigned')
        self.assertEqual(assignment_audit.project, self.project)
        self.assertEqual(assignment_audit.new_value, {'project_member_id': self.project_member.pk})
        deadline_audit = AuditLog.objects.get(action='task_modified')
        self.assertEqual(deadline_audit.previous_value['deadline'], (updated_deadline - timedelta(days=2)).isoformat())
        self.assertEqual(deadline_audit.new_value['deadline'], updated_deadline.isoformat())
        role_audit = AuditLog.objects.get(action='leadership_transferred')
        self.assertEqual(role_audit.group, self.group)
        self.assertEqual(role_audit.previous_value['target_role'], 'member')
        self.assertEqual(
            role_audit.previous_value['leader_membership_ids'],
            [GroupMember.objects.get(group=self.group, user=self.leader).pk],
        )
        self.assertEqual(role_audit.new_value['role'], 'leader')

        self.client.force_login(self.member)
        response = self.client.get(reverse('collaboration:activity-feed'), {'type': 'audit'})
        self.assertContains(response, 'a attribué Audited task')
        self.assertContains(response, 'a modifié la tâche Audited task')

    def test_tasks_with_dependents_cannot_be_deleted(self):
        from collaboration.services.task_delete_service import delete_task

        dependent = Task.objects.create(
            project=self.project, title='Dependent task', start_date=self.task.start_date,
            deadline=self.task.deadline,
        )
        dependent.depends_on.add(self.task)

        with self.assertRaisesMessage(ValueError, 'Retirez les dépendances'):
            delete_task(self.task, self.leader)
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())

    def test_group_and_project_with_work_history_cannot_be_permanently_deleted(self):
        from collaboration.services.group_delete_service import delete_group
        from collaboration.services.project_delete_service import delete_project

        with self.assertRaisesMessage(ValueError, 'Archivez-le'):
            delete_project(self.project, self.leader)
        with self.assertRaisesMessage(ValueError, 'Archivez-le'):
            delete_group(self.group, self.leader)

        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())

    def test_audit_values_exclude_credentials(self):
        from collaboration.services.audit_service import record_audit_event

        audit = record_audit_event(
            self.leader, 'test_event', self.task, 'An audit event.',
            new_value={'password': 'do-not-store', 'access_token': 'do-not-store', 'status': 'todo'},
        )

        self.assertEqual(audit.new_value, {'status': 'todo'})


class UniSphereIntegrationTests(TestCase):
    """Intégration dans UniSphere : chaque page de l'espace Collaboration s'ouvre
    dans la coquille de la plateforme (barre latérale + sous-menu) avec de vraies données."""

    def setUp(self):
        import tempfile
        self.media_dir = tempfile.TemporaryDirectory()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        self.media_override.enable()
        users = get_user_model().objects
        self.leader = users.create_user(username='chef-projet', password='pw', first_name='Asma', last_name='Chef')
        self.member = users.create_user(username='coequipier', password='pw', first_name='Sami', last_name='Membre')
        today = timezone.localdate()
        self.group = create_group('Équipe PFE', 'Projet de fin d’études', self.leader, max_members=5)
        self.member_gm = GroupMember.objects.create(group=self.group, user=self.member, role='member', status='active')
        self.project = Project.objects.create(group=self.group, title='Plateforme de stages', start_date=today,
                                              deadline=today + timedelta(days=30))
        role = ProjectRole.objects.create(project=self.project, name='Développeur')
        pm = ProjectMember.objects.create(project=self.project, group_member=self.member_gm, role=role)
        self.task = Task.objects.create(project=self.project, title='Maquettes', start_date=today,
                                        deadline=today + timedelta(days=5), created_by=self.leader)
        TaskAssignment.objects.create(task=self.task, project_member=pm)
        ProjectMilestone.objects.create(project=self.project, title='Prototype', start_date=today, due_date=today + timedelta(days=10))
        TeamContract.objects.create(group=self.group, rules='Respect des délais', objectives='Livrer le prototype')
        self.meeting = Meeting.objects.create(project=self.project, title='Réunion de lancement', date=today,
                                              start_time=time(10), end_time=time(11), organizer=self.leader)
        MeetingMinutes.objects.create(meeting=self.meeting, discussion_summary='Répartition des rôles', created_by=self.leader)
        Decision.objects.create(meeting=self.meeting, title='Choisir le framework', created_by=self.leader)
        create_discussion(self.leader, 'Bienvenue @coequipier', group=self.group)
        self.conversation = get_or_create_conversation(self.leader, self.member)
        send_direct_message(self.leader, self.conversation, 'On se voit demain ?')
        self.client.force_login(self.leader)
        self.client.post(reverse('collaboration:shared-file-upload'), {
            'visibility': 'group', 'group': self.group.pk,
            'file': SimpleUploadedFile('cahier.txt', b'Cahier des charges', content_type='text/plain'),
        })
        self.file = SharedFile.objects.first()

    def tearDown(self):
        self.media_override.disable()
        self.media_dir.cleanup()

    def test_every_page_renders_inside_the_platform_shell(self):
        g, p, t, m = self.group.pk, self.project.pk, self.task.pk, self.meeting.pk
        pages = [
            ('group-list', []), ('group-discover', []), ('group-my-requests', []),
            ('group-review-requests', []), ('group-create', []), ('invitation-list', []), ('project-list', []),
            ('project-archived-list', []), ('project-create', []), ('team-performance', []), ('task-list', []),
            ('task-create', []), ('shared-file-list', []), ('shared-file-upload', []), ('activity-feed', []),
            ('notification-list', []), ('message-inbox', []), ('meeting-list', []), ('meeting-calendar', []),
            ('meeting-create', []),
            ('group-detail', [g]), ('group-update', [g]), ('group-delete', [g]), ('group-discussions', [g]),
            ('group-files', [g]),
            ('project-detail', [p]), ('project-analytics', [p]), ('project-evaluations', [p]),
            ('project-discussions', [p]), ('project-files', [p]), ('project-update', [p]),
            ('project-delete', [p]), ('project-timeline', [p]), ('project-milestone-create', [p]),
            ('task-detail', [t]), ('task-update', [t]), ('task-delete', [t]),
            ('meeting-detail', [m]), ('meeting-update', [m]), ('meeting-delete', [m]),
            ('conversation-detail', [self.conversation.pk]),
        ]
        if self.file:
            pages.append(('shared-file-detail', [self.file.pk]))
        for name, args in pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(f'collaboration:{name}', args=args), follow=True)
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn('collab-tabs', html)          # sous-menu Collaboration
                self.assertIn('Projets &amp; tâches', html)  # section de la barre latérale UniSphere

    def test_csv_report_and_file_download(self):
        response = self.client.get(reverse('collaboration:project-report', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        text = response.content.decode('utf-8')
        self.assertTrue(text.startswith('﻿') and text.count('﻿') == 1)  # BOM une seule fois
        self.assertIn('Maquettes;À faire', text)
        self.assertIn('Sami Membre', text)
        self.assertIsNotNone(self.file, "l'envoi de fichier a échoué")
        response = self.client.get(reverse('collaboration:shared-file-download', args=[self.file.pk]))
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_post_only_actions_refuse_get(self):
        for name, pk in (('group-contract', self.group.pk), ('project-manage', self.project.pk)):
            self.assertEqual(self.client.get(reverse(f'collaboration:{name}', args=[pk])).status_code, 405)

    def test_platform_pages_still_work_and_link_to_collaboration(self):
        response = self.client.get(reverse('courses:profile'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(reverse('collaboration:project-list'), response.content.decode())


class AcademicLevelScopingTests(TestCase):
    """Un étudiant ne voit, ne rejoint et n'est invité que dans les groupes de sa classe."""

    def _student(self, username, level):
        from courses.models import UserProfile
        user = get_user_model().objects.create_user(username=username, password='pw')
        UserProfile.objects.update_or_create(user=user, defaults={'role': 'student', 'academic_level': level})
        return user

    def setUp(self):
        self.a1 = self._student('a1', '1A')
        self.a1_bis = self._student('a1bis', '1A')
        self.b2 = self._student('b2', '2A')
        self.group_1a = create_group('Équipe 1A', '', self.a1, max_members=4)
        self.group_2a = create_group('Équipe 2A', '', self.b2, max_members=4)

    def test_group_takes_creator_level(self):
        self.assertEqual(self.group_1a.academic_level, '1A')
        self.assertEqual(self.group_2a.academic_level, '2A')

    def test_discovery_lists_only_own_level(self):
        self.client.force_login(self.a1_bis)
        page = self.client.get(reverse('collaboration:group-discover')).content.decode()
        self.assertIn('Équipe 1A', page)
        self.assertNotIn('Équipe 2A', page)

    def test_other_level_group_page_is_hidden(self):
        self.client.force_login(self.a1_bis)
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[self.group_2a.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[self.group_1a.pk])).status_code, 200)

    def test_join_and_invite_refused_across_levels(self):
        from collaboration.services.group_membership_service import request_group_membership
        from collaboration.services.invitation_service import send_invitation
        with self.assertRaises(ValueError):
            request_group_membership(self.group_2a, self.a1_bis)
        with self.assertRaises(ValueError):
            send_invitation(self.group_1a, self.b2, self.a1)
        self.assertTrue(request_group_membership(self.group_1a, self.a1_bis))

    def test_invite_candidates_are_classmates(self):
        self.client.force_login(self.a1)
        context = self.client.get(reverse('collaboration:group-detail', args=[self.group_1a.pk])).context
        self.assertEqual(list(context['invite_candidates']), [self.a1_bis])


class OpenGroupWithoutLevelTests(AcademicLevelScopingTests):
    def test_group_without_level_is_open_to_every_class(self):
        from courses.models import UserProfile
        teacher_like = get_user_model().objects.create_user(username='tuteur', password='pw')
        UserProfile.objects.update_or_create(user=teacher_like, defaults={'role': 'teacher'})
        open_group = create_group('Encadrement', '', teacher_like, max_members=6)
        self.assertEqual(open_group.academic_level, '')
        self.client.force_login(self.b2)
        self.assertContains(self.client.get(reverse('collaboration:group-discover')), 'Encadrement')
        self.assertEqual(self.client.get(reverse('collaboration:group-detail', args=[open_group.pk])).status_code, 200)


class AsmaFeatureCompletionTests(TestCase):
    """Fonctions ajoutées au cahier des charges collaboration : objectifs, dépendances du Gantt,
    mentions et réactions, présence réelle, rappels automatiques, statistiques et évaluations."""

    def setUp(self):
        ProjectAnalyticsAndEvaluationTests.setUp(self)

    def test_completed_at_follows_status(self):
        from collaboration.models import Task as T
        task = T.objects.get(pk=self.upcoming_task.pk)
        self.assertIsNone(task.completed_at)
        update_task_status(task, self.leader, 'in_progress')
        update_task_status(task, self.leader, 'completed')
        task.refresh_from_db()
        self.assertIsNotNone(task.completed_at)
        update_task_status(task, self.leader, 'in_progress')
        task.refresh_from_db()
        self.assertIsNone(task.completed_at)

    def test_measurable_objectives(self):
        from collaboration.models import ProjectObjective
        url = reverse('collaboration:project-manage', args=[self.project.pk])
        self.client.force_login(self.member)
        self.client.post(url, {'action': 'objective_add', 'title': 'Refus', 'target_value': '10'})
        self.assertFalse(ProjectObjective.objects.exists())  # réservé au responsable
        self.client.force_login(self.leader)
        self.client.post(url, {'action': 'objective_add', 'title': 'Pages du rapport', 'target_value': '40', 'unit': 'pages'})
        objective = ProjectObjective.objects.get()
        self.client.force_login(self.member)
        self.client.post(url, {'action': 'objective_progress', 'objective': objective.pk, 'current_value': '30'})
        objective.refresh_from_db()
        self.assertEqual(objective.progress, 75)
        self.assertFalse(objective.achieved)
        self.client.post(url, {'action': 'objective_progress', 'objective': objective.pk, 'current_value': '40'})
        objective.refresh_from_db()
        self.assertTrue(objective.achieved)
        page = self.client.get(reverse('collaboration:project-detail', args=[self.project.pk]))
        self.assertContains(page, 'Objectifs mesurables')
        self.assertContains(page, 'Pages du rapport')
        self.assertContains(page, '1 / 1 atteint(s)')
        self.client.force_login(self.outsider)
        self.client.post(url, {'action': 'objective_progress', 'objective': objective.pk, 'current_value': '1'})
        objective.refresh_from_db()
        self.assertEqual(objective.current_value, 40)

    def test_gantt_shows_dependencies(self):
        add_task_dependency(self.upcoming_task, self.overdue_task, self.leader)
        self.client.force_login(self.member)
        page = self.client.get(reverse('collaboration:project-timeline', args=[self.project.pk]))
        self.assertContains(page, 'Bloquée par')
        self.assertContains(page, 'Overdue task')

    def test_task_comment_mention_and_reactions(self):
        from collaboration.models import Notification, TaskComment, TaskCommentReaction
        self.client.force_login(self.member)
        url = reverse('collaboration:task-interaction', args=[self.completed_task.pk, 'comment'])
        self.client.post(url, {'body': 'Peux-tu relire @analytics-other et @analytics-outsider ?'})
        self.assertTrue(Notification.objects.filter(recipient=self.other_member, category='mention').exists())
        self.assertFalse(Notification.objects.filter(recipient=self.outsider).exists())  # hors du groupe
        comment = TaskComment.objects.get()
        react = reverse('collaboration:task-interaction', args=[self.completed_task.pk, 'comment-react'])
        self.client.post(react, {'comment': comment.pk, 'reaction': '👍'})
        self.assertEqual(TaskCommentReaction.objects.count(), 1)
        self.client.post(react, {'comment': comment.pk, 'reaction': '👍'})  # second clic : retirée
        self.assertEqual(TaskCommentReaction.objects.count(), 0)
        self.client.post(react, {'comment': comment.pk, 'reaction': '💣'})
        self.assertEqual(TaskCommentReaction.objects.count(), 0)

    def test_direct_message_reaction(self):
        from collaboration.models import DirectMessageReaction
        conversation = get_or_create_conversation(self.member, self.other_member)
        message = send_direct_message(self.member, conversation, 'Bonjour')
        self.client.force_login(self.other_member)
        url = reverse('collaboration:conversation-detail', args=[conversation.pk])
        self.client.post(url, {'action': 'react', 'message': message.pk, 'reaction': '❤️'})
        self.assertEqual(DirectMessageReaction.objects.get().user, self.other_member)
        self.assertContains(self.client.get(url), '❤️ 1')
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(url, {'action': 'react', 'message': message.pk, 'reaction': '👍'}).status_code, 404)

    def _meeting(self, day):
        meeting = Meeting.objects.create(project=self.project, title='Point', date=day,
            start_time=time(10, 0), end_time=time(11, 0), organizer=self.leader)
        for link in (self.member_link, self.other_member_link):
            MeetingAttendance.objects.create(meeting=meeting, group_member=link, status='accepted')
        return meeting

    def test_meeting_presence_and_attendance_rate(self):
        meeting = self._meeting(self.today - timedelta(days=1))
        a_member = meeting.attendances.get(group_member=self.member_link)
        a_other = meeting.attendances.get(group_member=self.other_member_link)
        url = reverse('collaboration:meeting-presence', args=[meeting.pk])
        self.client.force_login(self.member)
        self.client.post(url, {f'presence_{a_member.pk}': 'present'})
        a_member.refresh_from_db()
        self.assertEqual(a_member.presence, '')  # seul l'organisateur / responsable
        self.client.force_login(self.leader)
        self.client.post(url, {f'presence_{a_member.pk}': 'present', f'presence_{a_other.pk}': 'absent'})
        a_member.refresh_from_db()
        self.assertEqual(a_member.presence, 'present')
        future = self._meeting(self.today + timedelta(days=3))
        attendance = future.attendances.first()
        self.client.post(reverse('collaboration:meeting-presence', args=[future.pk]), {f'presence_{attendance.pk}': 'present'})
        attendance.refresh_from_db()
        self.assertEqual(attendance.presence, '')  # pas avant la réunion
        page = self.client.get(reverse('collaboration:team-performance') + f'?project={self.project.pk}')
        self.assertEqual(page.context['team']['attendance_rate'], 50)

    def test_reminders_run_automatically_once_per_interval(self):
        from django.core.cache import cache
        from collaboration.models import Notification
        from collaboration.services.task_reminder_service import run_due_reminders_if_needed
        cache.delete('collaboration:auto-reminders')
        self._meeting(self.today)  # réunion imminente
        Meeting.objects.update(start_time=(timezone.localtime() + timedelta(hours=2)).time(),
                               end_time=(timezone.localtime() + timedelta(hours=3)).time(),
                               date=timezone.localdate(timezone.now() + timedelta(hours=2)))
        self.client.force_login(self.member)
        self.client.get(reverse('collaboration:project-list'))
        self.assertTrue(Notification.objects.filter(recipient=self.member, category='task').exists())
        self.assertTrue(Notification.objects.filter(recipient=self.member, category='meeting').exists())
        self.assertFalse(run_due_reminders_if_needed())  # déjà fait dans ce quart d'heure
        cache.delete('collaboration:auto-reminders')

    def test_individual_and_team_insights(self):
        from collaboration.services.insights_service import member_insights, workload_imbalance
        Task.objects.filter(pk=self.completed_task.pk).update(completed_at=timezone.now())
        create_discussion(self.member, 'Idée', project=self.project)
        rows = member_insights([self.member_project_member])
        data = rows[self.member_project_member.pk]
        self.assertEqual(data['tasks_completed'], 1)
        self.assertEqual(data['tasks_overdue'], 1)
        self.assertEqual(data['avg_completion_days'], 4.0)  # début il y a 4 jours, clôturée aujourd'hui
        self.assertEqual(data['estimated_hours'], 5.0)
        self.assertEqual(data['actual_hours'], 5.0)
        self.assertEqual(data['discussions'], 1)
        self.assertEqual(data['weekly_total'], 1)
        self.assertEqual(data['weekly'][-1]['count'], 1)
        imbalance = workload_imbalance(self.project)
        self.assertEqual(imbalance['basis'], 'heures estimées')
        statuses = {row['member']: row['status'] for row in imbalance['members']}
        self.assertEqual(statuses[self.leader], 'under')  # aucune tâche ouverte
        self.client.force_login(self.member)
        page = self.client.get(reverse('collaboration:team-performance') + f'?project={self.project.pk}')
        self.assertContains(page, 'Statistiques individuelles')
        self.assertContains(page, 'Progression individuelle dans le temps')
        self.assertContains(page, 'Déséquilibre de charge détecté')
        self.assertEqual(page.context['team']['delayed_tasks'], 1)
        self.assertEqual(page.context['team']['completed_tasks'], 1)

    def test_contribution_report_csv(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse('collaboration:project-contribution-report', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8-sig')
        self.assertIn('Rapport de contribution', content)
        self.assertIn('analytics-member', content)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('collaboration:project-contribution-report', args=[self.project.pk])).status_code, 404)

    def test_self_assessment_and_anonymous_feedback(self):
        url = reverse('collaboration:project-evaluations', args=[self.project.pk])
        scores = {'collaboration_score': '4', 'communication_score': '4', 'reliability_score': '4',
                  'participation_score': '4', 'work_quality_score': '4'}
        self.client.force_login(self.member)
        self.client.post(url, {**scores, 'project_member': self.member_project_member.pk, 'feedback': 'Je progresse'})
        self.client.post(url, {**scores, 'project_member': self.other_project_member.pk,
                               'feedback': 'Retour honnête', 'is_anonymous': 'on'})
        own = ContributionEvaluation.objects.get(project_member=self.member_project_member)
        self.assertTrue(own.is_self_assessment)
        self.assertFalse(own.is_anonymous)
        summary = get_evaluation_summary(self.project)
        self.assertEqual(summary['submitted'], 1)  # l'auto-évaluation n'entre pas dans les moyennes des pairs
        self.assertEqual(len(summary['self_assessments']), 1)
        self.client.force_login(self.other_member)
        page = self.client.get(url).content.decode()
        self.assertIn('Retour honnête', page)
        self.assertIn('Anonyme', page)
        self.assertIn('Auto-évaluations', page)
        self.client.force_login(self.leader)
        self.assertNotIn('analytics-member</td><td>analytics-other', self.client.get(url).content.decode())
