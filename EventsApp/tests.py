from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ClubsApp.models import Clubs, ClubsMembersBoard

from .models import Discussions, Evenements


class EventAccessTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.chair = user_model.objects.create_user(
            username="chair",
            password="test-password-123",
        )
        self.attendee = user_model.objects.create_user(
            username="attendee",
            password="test-password-123",
        )
        self.admin = user_model.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="test-password-123",
        )
        self.club = Clubs.objects.create(name="Robotics", description="Robotics club")
        ClubsMembersBoard.objects.create(
            club=self.club,
            member=self.chair,
            board_role="chair",
        )
        self.event = self.create_event()

    def create_event(self, **overrides):
        today = timezone.localdate()
        fields = {
            "club": self.club,
            "title": "Campus event",
            "description": "A campus event",
            "start_date": today,
            "end_date": today + timedelta(days=1),
            "type_evenement": "onsite",
            "latitude": 36.8,
            "longitude": 10.1,
        }
        fields.update(overrides)
        return Evenements.objects.create(**fields)

    def test_only_chair_and_superuser_can_update_event(self):
        self.client.force_login(self.attendee)
        self.assertEqual(
            self.client.get(reverse("events:update", args=[self.event.pk])).status_code,
            404,
        )

        self.client.force_login(self.chair)
        self.assertEqual(
            self.client.get(reverse("events:update", args=[self.event.pk])).status_code,
            200,
        )

    def test_update_form_renders_existing_dates_in_html_date_format(self):
        self.client.force_login(self.chair)
        response = self.client.get(
            reverse("events:update", args=[self.event.pk])
        )

        self.assertContains(response, f'value="{self.event.start_date.isoformat()}"')
        self.assertContains(response, f'value="{self.event.end_date.isoformat()}"')

    def test_chair_can_confirm_and_delete_event(self):
        self.client.force_login(self.chair)
        url = reverse("events:delete", args=[self.event.pk])

        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url)

        self.assertRedirects(response, reverse("events:liste"))
        self.assertFalse(Evenements.objects.filter(pk=self.event.pk).exists())

    def test_only_chairs_can_create_events(self):
        ClubsMembersBoard.objects.create(
            club=self.club,
            member=self.attendee,
            board_role="member",
        )
        self.client.force_login(self.attendee)

        self.assertEqual(
            self.client.get(reverse("events:create")).status_code,
            403,
        )

    @override_settings(LIVEKIT_URL="", LIVEKIT_API_KEY="", LIVEKIT_API_SECRET="")
    def test_online_event_requires_livekit_configuration(self):
        self.client.force_login(self.chair)

        response = self.client.post(
            reverse("events:create"),
            {
                "club": self.club.pk,
                "title": "Online campus event",
                "description": "A test meeting",
                "start_date": timezone.localdate().isoformat(),
                "end_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
                "type_evenement": "online",
                "latitude": "36.8",
                "longitude": "10.1",
                "paid_event": "",
                "price_participation": "0",
                "nbr_participants": "10",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "configuration LiveKit")
        self.assertFalse(Evenements.objects.filter(title="Online campus event").exists())

    @override_settings(
        LIVEKIT_URL="wss://livekit.example.test",
        LIVEKIT_API_KEY="test-key",
        LIVEKIT_API_SECRET="test-secret",
    )
    def test_online_event_creates_room_and_meeting_link(self):
        async def create_room(event):
            event.room_name = f"room-{event.pk}"
            event.room_sid = "test-room-sid"

        self.client.force_login(self.chair)
        with patch.object(Evenements, "create_link_event", create_room):
            response = self.client.post(
                reverse("events:create"),
                {
                    "club": self.club.pk,
                    "title": "Online campus event",
                    "description": "A test meeting",
                    "start_date": timezone.localdate().isoformat(),
                    "end_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
                    "type_evenement": "online",
                    "latitude": "36.8",
                    "longitude": "10.1",
                    "paid_event": "",
                    "price_participation": "0",
                    "nbr_participants": "10",
                    "participants-TOTAL_FORMS": "0",
                    "participants-INITIAL_FORMS": "0",
                    "participants-MIN_NUM_FORMS": "0",
                    "participants-MAX_NUM_FORMS": "1000",
                },
            )

        self.assertRedirects(response, reverse("events:liste"))
        event = Evenements.objects.get(title="Online campus event")
        self.assertEqual(event.room_name, f"room-{event.pk}")
        self.assertEqual(event.room_sid, "test-room-sid")
        self.assertEqual(
            event.online_link,
            f"http://testserver/events/event/{event.pk}/meeting",
        )

        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("events:update", args=[self.event.pk])).status_code,
            200,
        )

    def test_updating_to_onsite_clears_online_link_in_database(self):
        Evenements.objects.filter(pk=self.event.pk).update(
            online_link="https://example.test/events/meeting"
        )
        self.event.refresh_from_db()
        self.event.type_evenement = "onsite"

        self.event.save(update_fields=["type_evenement"])
        self.event.refresh_from_db()

        self.assertIsNone(self.event.online_link)

    def test_updating_to_online_sets_link_for_an_existing_room(self):
        self.event.room_name = "existing-room"
        self.event.save(update_fields=["room_name"])
        self.client.force_login(self.chair)

        response = self.client.post(
            reverse("events:update", args=[self.event.pk]),
            {
                "club": str(self.club.pk),
                "title": self.event.title,
                "description": self.event.description,
                "start_date": self.event.start_date.isoformat(),
                "end_date": self.event.end_date.isoformat(),
                "type_evenement": "online",
                "latitude": str(self.event.latitude),
                "longitude": str(self.event.longitude),
                "paid_event": "",
                "price_participation": "0",
                "nbr_participants": str(self.event.nbr_participants),
                "participants-TOTAL_FORMS": "0",
                "participants-INITIAL_FORMS": "0",
                "participants-MIN_NUM_FORMS": "0",
                "participants-MAX_NUM_FORMS": "1000",
            },
        )

        self.assertRedirects(response, reverse("events:liste"))
        self.event.refresh_from_db()
        self.assertEqual(self.event.type_evenement, "online")
        self.assertEqual(
            self.event.online_link,
            f"http://testserver/events/event/{self.event.pk}/meeting",
        )

    @override_settings(
        LIVEKIT_URL="wss://livekit.example.test",
        LIVEKIT_API_KEY="test-key",
        LIVEKIT_API_SECRET="test-secret",
    )
    def test_public_event_update_from_onsite_to_online_provisions_link(self):
        async def create_room(event):
            event.room_name = f"room-{event.pk}"
            event.room_sid = "updated-room-sid"

        self.client.force_login(self.chair)
        with patch.object(Evenements, "create_link_event", create_room):
            response = self.client.post(
                reverse("events:update", args=[self.event.pk]),
                {
                    "club": str(self.club.pk),
                    "title": self.event.title,
                    "description": self.event.description,
                    "start_date": self.event.start_date.isoformat(),
                    "end_date": self.event.end_date.isoformat(),
                    "type_evenement": "online",
                    "latitude": str(self.event.latitude),
                    "longitude": str(self.event.longitude),
                    "paid_event": "",
                    "price_participation": "0",
                    "nbr_participants": str(self.event.nbr_participants),
                    "participants-TOTAL_FORMS": "0",
                    "participants-INITIAL_FORMS": "0",
                    "participants-MIN_NUM_FORMS": "0",
                    "participants-MAX_NUM_FORMS": "1000",
                },
            )

        self.assertRedirects(response, reverse("events:liste"))
        self.event.refresh_from_db()
        self.assertEqual(self.event.type_evenement, "online")
        self.assertEqual(
            self.event.online_link,
            f"http://testserver/events/event/{self.event.pk}/meeting",
        )

    @override_settings(
        LIVEKIT_URL="wss://livekit.example.test",
        LIVEKIT_API_KEY="test-key",
        LIVEKIT_API_SECRET="test-secret",
    )
    def test_student_dashboard_update_from_onsite_to_online_provisions_link(self):
        async def create_room(event):
            event.room_name = f"room-{event.pk}"
            event.room_sid = "dashboard-room-sid"

        ClubsMembersBoard.objects.create(
            club=self.club,
            member=self.attendee,
            board_role="chair",
        )
        self.client.force_login(self.attendee)
        dashboard_url = reverse("courses:student_dashboard")
        with patch.object(Evenements, "create_link_event", create_room):
            response = self.client.post(
                f"{dashboard_url}?section=events",
                {
                    "section": "events",
                    "dashboard_action": "save_event",
                    "edit_event": str(self.event.pk),
                    "club": str(self.club.pk),
                    "title": self.event.title,
                    "description": self.event.description,
                    "start_date": self.event.start_date.isoformat(),
                    "end_date": self.event.end_date.isoformat(),
                    "type_evenement": "online",
                    "latitude": str(self.event.latitude),
                    "longitude": str(self.event.longitude),
                    "paid_event": "",
                    "price_participation": "0",
                    "nbr_participants": str(self.event.nbr_participants),
                    "participants-TOTAL_FORMS": "0",
                    "participants-INITIAL_FORMS": "0",
                    "participants-MIN_NUM_FORMS": "0",
                    "participants-MAX_NUM_FORMS": "1000",
                },
            )

        self.assertRedirects(response, f"{dashboard_url}?section=events")
        self.event.refresh_from_db()
        self.assertEqual(self.event.type_evenement, "online")
        self.assertEqual(
            self.event.online_link,
            f"http://testserver/events/event/{self.event.pk}/meeting",
        )

    @override_settings(
        LIVEKIT_URL="wss://livekit.example.test",
        LIVEKIT_API_KEY="test-key",
        LIVEKIT_API_SECRET="test-secret",
    )
    def test_console_update_from_onsite_to_online_provisions_link(self):
        async def create_room(event):
            event.room_name = f"room-{event.pk}"
            event.room_sid = "console-room-sid"

        self.client.force_login(self.admin)
        with patch.object(Evenements, "create_link_event", create_room):
            response = self.client.post(
                reverse("courses:admin_event_edit", args=[self.event.pk]),
                {
                    "club": str(self.club.pk),
                    "title": self.event.title,
                    "description": self.event.description,
                    "start_date": self.event.start_date.isoformat(),
                    "end_date": self.event.end_date.isoformat(),
                    "type_evenement": "online",
                    "latitude": str(self.event.latitude),
                    "longitude": str(self.event.longitude),
                    "paid_event": "",
                    "price_participation": "0",
                    "nbr_participants": str(self.event.nbr_participants),
                },
            )

        self.assertRedirects(response, reverse("courses:admin_events"))
        self.event.refresh_from_db()
        self.assertEqual(self.event.type_evenement, "online")
        self.assertEqual(
            self.event.online_link,
            f"http://testserver/events/event/{self.event.pk}/meeting",
        )

    @override_settings(
        LIVEKIT_URL="wss://livekit.example.test",
        LIVEKIT_API_KEY="test-key",
        LIVEKIT_API_SECRET="test-secret",
    )
    def test_django_admin_update_from_onsite_to_online_provisions_link(self):
        async def create_room(event):
            event.room_name = f"room-{event.pk}"
            event.room_sid = "django-admin-room-sid"

        self.client.force_login(self.admin)
        with patch.object(Evenements, "create_link_event", create_room):
            response = self.client.post(
                reverse("admin:EventsApp_evenements_change", args=[self.event.pk]),
                {
                    "club": str(self.club.pk),
                    "title": self.event.title,
                    "description": self.event.description,
                    "start_date": self.event.start_date.isoformat(),
                    "end_date": self.event.end_date.isoformat(),
                    "type_evenement": "online",
                    "participants": [str(self.attendee.pk)],
                    "paid_event": "",
                    "price_participation": "0",
                    "latitude": str(self.event.latitude),
                    "longitude": str(self.event.longitude),
                    "nbr_participants": str(self.event.nbr_participants),
                    "_save": "Save",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.event.refresh_from_db()
        self.assertEqual(self.event.type_evenement, "online")
        self.assertEqual(
            self.event.online_link,
            f"http://testserver/events/event/{self.event.pk}/meeting",
        )

    def test_enrollment_unlocks_event_discussion(self):
        self.client.force_login(self.attendee)
        list_url = reverse("events:liste")
        self.assertContains(self.client.get(list_url), "S’inscrire")
        discussion_url = reverse("events:discussion", args=[self.event.pk])
        self.assertEqual(self.client.get(discussion_url).status_code, 404)

        self.client.post(reverse("events:enroll", args=[self.event.pk]))
        self.assertTrue(self.event.participants.filter(pk=self.attendee.pk).exists())
        self.assertEqual(
            self.client.get(discussion_url).status_code,
            200,
        )

        response = self.client.post(
            discussion_url,
            {"body": "See you there!"},
        )
        self.assertRedirects(response, discussion_url)
        self.assertTrue(
            Discussions.objects.filter(
                event=self.event,
                author=self.attendee,
                body="See you there!",
            ).exists()
        )

    def test_online_meeting_page_renders_for_an_event_with_a_room(self):
        self.event.type_evenement = "online"
        self.event.room_name = "test-room"
        self.event.save(update_fields=["type_evenement", "room_name"])

        response = self.client.get(reverse("events:meeting", args=[self.event.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rejoindre la réunion")
        self.assertContains(response, "livekit_meeting.js")

    def test_event_organizer_can_join_online_meeting_without_attendee_enrollment(
        self,
    ):
        self.event.type_evenement = "online"
        self.event.room_name = "test-room"
        self.event.save(update_fields=["type_evenement", "room_name"])
        self.client.force_login(self.chair)

        response = self.client.get(reverse("events:liste"))

        self.assertContains(response, "Rejoindre la réunion")
        self.assertFalse(self.event.participants.filter(pk=self.chair.pk).exists())
        self.assertContains(
            self.client.get(reverse("courses:front_home")),
            reverse("events:meeting", args=[self.event.pk]),
        )

        with patch("EventsApp.views.api.AccessToken") as access_token:
            token_builder = access_token.return_value
            token_builder.with_identity.return_value = token_builder
            token_builder.with_name.return_value = token_builder
            token_builder.with_grants.return_value = token_builder
            token_builder.to_jwt.return_value = "test-token"
            token_response = self.client.post(
                reverse("events:meeting-token", args=[self.event.pk])
            )

        self.assertEqual(token_response.status_code, 200)
        self.assertEqual(token_response.json()["token"], "test-token")

    def test_nonparticipant_nonorganizer_cannot_get_meeting_token(self):
        self.event.type_evenement = "online"
        self.event.room_name = "test-room"
        self.event.save(update_fields=["type_evenement", "room_name"])
        self.client.force_login(self.attendee)

        response = self.client.post(
            reverse("events:meeting-token", args=[self.event.pk])
        )

        self.assertEqual(response.status_code, 403)

    def test_paid_event_cannot_be_enrolled_without_payment(self):
        paid_event = self.create_event(title="Paid event", paid_event=True)
        self.client.force_login(self.attendee)

        self.client.post(reverse("events:enroll", args=[paid_event.pk]))

        self.assertFalse(
            paid_event.participants.filter(pk=self.attendee.pk).exists()
        )

    def test_organizer_board_members_cannot_enroll_from_homepage_or_post(self):
        board_member = get_user_model().objects.create_user(
            username="board-member",
            password="test-password-123",
        )
        ClubsMembersBoard.objects.create(
            club=self.club,
            member=board_member,
            board_role="member",
        )
        self.client.force_login(board_member)

        response = self.client.get(reverse("courses:front_home"))

        self.assertContains(response, "Membre du bureau organisateur")
        self.assertNotContains(
            response,
            reverse("events:enroll", args=[self.event.pk]),
        )
        self.client.post(reverse("events:enroll", args=[self.event.pk]))

        self.assertFalse(self.event.participants.filter(pk=board_member.pk).exists())

    def test_public_home_previews_events_and_links_to_sign_in(self):
        response = self.client.get(reverse("courses:front_home"))

        self.assertContains(response, self.event.title)
        self.assertContains(
            response,
            f"{reverse('login')}?next={reverse('events:liste')}",
        )
        self.assertContains(response, reverse("clubs:liste"))

    def test_student_dashboard_links_to_clubs_and_events(self):
        self.client.force_login(self.attendee)
        dashboard_url = reverse("courses:student_dashboard")

        home_response = self.client.get(reverse("courses:front_home"))
        self.assertContains(home_response, reverse("clubs:liste"))
        self.assertContains(home_response, reverse("events:liste"))
        self.assertNotContains(home_response, f"{dashboard_url}?section=clubs")
        self.assertNotContains(home_response, f"{dashboard_url}?section=events")

        response = self.client.get(dashboard_url)

        self.assertContains(response, self.event.title)
        self.assertContains(response, reverse("events:enroll", args=[self.event.pk]))
        self.assertContains(response, f"{dashboard_url}?section=clubs")
        self.assertContains(response, f"{dashboard_url}?section=events")

        self.event.participants.add(self.attendee)
        response = self.client.get(dashboard_url)
        self.assertContains(response, "Vous êtes inscrit")

    def test_student_dashboard_sections_render_clubs_and_event_actions_inline(self):
        self.client.force_login(self.attendee)
        dashboard_url = reverse("courses:student_dashboard")

        clubs_response = self.client.get(dashboard_url, {"section": "clubs"})
        self.assertContains(clubs_response, "Proposer un club")
        self.assertContains(clubs_response, 'name="dashboard_action" value="save_club"')
        self.assertContains(clubs_response, self.club.name)

        events_response = self.client.get(dashboard_url, {"section": "events"})
        self.assertContains(events_response, self.event.title)
        self.assertContains(events_response, "S’inscrire")
        self.assertContains(events_response, dashboard_url + "?section=events")

    def test_student_can_create_club_from_dashboard(self):
        self.client.force_login(self.attendee)
        dashboard_url = reverse("courses:student_dashboard")
        response = self.client.post(
            f"{dashboard_url}?section=clubs",
            {
                "section": "clubs",
                "dashboard_action": "save_club",
                "name": "Art Club",
                "description": "A campus art club",
                "Active": "on",
                "field_club": "Arts",
                "membership_fee": "0",
                "free_club": "on",
                "board-TOTAL_FORMS": "1",
                "board-INITIAL_FORMS": "0",
                "board-MIN_NUM_FORMS": "0",
                "board-MAX_NUM_FORMS": "1000",
                "board-0-id": "",
                "board-0-member": "",
                "board-0-board_role": "",
                "board-0-DELETE": "",
            },
        )

        self.assertRedirects(response, f"{dashboard_url}?section=clubs")
        club = Clubs.objects.get(name="Art Club")
        self.assertEqual(club.status, "pending")
        self.assertTrue(
            ClubsMembersBoard.objects.filter(
                club=club,
                member=self.attendee,
                board_role="chair",
            ).exists()
        )

    def test_chair_can_update_and_delete_club_from_dashboard(self):
        self.club.accepted = True
        self.club.save(update_fields=["accepted"])
        self.client.force_login(self.chair)
        dashboard_url = reverse("courses:student_dashboard")
        board_member = ClubsMembersBoard.objects.get(club=self.club, member=self.chair)

        response = self.client.post(
            f"{dashboard_url}?section=clubs",
            {
                "section": "clubs",
                "dashboard_action": "save_club",
                "edit_club": str(self.club.pk),
                "name": "Robotics Society",
                "description": self.club.description,
                "Active": "on",
                "field_club": "Technology",
                "membership_fee": "0",
                "free_club": "on",
                "board-TOTAL_FORMS": "2",
                "board-INITIAL_FORMS": "1",
                "board-MIN_NUM_FORMS": "0",
                "board-MAX_NUM_FORMS": "1000",
                "board-0-id": str(board_member.pk),
                "board-0-member": str(self.chair.pk),
                "board-0-board_role": "chair",
                "board-0-DELETE": "",
                "board-1-id": "",
                "board-1-member": "",
                "board-1-board_role": "",
                "board-1-DELETE": "",
            },
        )
        self.assertRedirects(response, f"{dashboard_url}?section=clubs")
        self.club.refresh_from_db()
        self.assertEqual(self.club.name, "Robotics Society")

        response = self.client.post(
            f"{dashboard_url}?section=clubs",
            {
                "section": "clubs",
                "dashboard_action": "delete_club",
                "club_id": str(self.club.pk),
            },
        )
        self.assertRedirects(response, f"{dashboard_url}?section=clubs")
        self.assertTrue(Clubs.objects.filter(pk=self.club.pk).exists())

        deletable_club = Clubs.objects.create(
            name="Old Club",
            description="No events",
            accepted=True,
        )
        ClubsMembersBoard.objects.create(
            club=deletable_club,
            member=self.chair,
            board_role="chair",
        )
        response = self.client.post(
            f"{dashboard_url}?section=clubs",
            {
                "section": "clubs",
                "dashboard_action": "delete_club",
                "club_id": str(deletable_club.pk),
            },
        )
        self.assertRedirects(response, f"{dashboard_url}?section=clubs")
        self.assertFalse(Clubs.objects.filter(pk=deletable_club.pk).exists())

    def test_chair_can_create_event_from_dashboard(self):
        self.client.force_login(self.chair)
        dashboard_url = reverse("courses:student_dashboard")
        response = self.client.post(
            f"{dashboard_url}?section=events",
            {
                "section": "events",
                "dashboard_action": "save_event",
                "club": str(self.club.pk),
                "title": "Dashboard event",
                "description": "Created in the dashboard",
                "start_date": timezone.localdate().isoformat(),
                "end_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
                "type_evenement": "onsite",
                "latitude": "36.8",
                "longitude": "10.1",
                "price_participation": "0",
                "nbr_participants": "10",
                "participants-TOTAL_FORMS": "1",
                "participants-INITIAL_FORMS": "0",
                "participants-MIN_NUM_FORMS": "0",
                "participants-MAX_NUM_FORMS": "1000",
                "participants-0-participant": "",
                "participants-0-DELETE": "",
            },
        )

        self.assertRedirects(response, f"{dashboard_url}?section=events")
        self.assertTrue(Evenements.objects.filter(title="Dashboard event").exists())

    def test_chair_can_update_and_delete_event_from_dashboard(self):
        self.client.force_login(self.chair)
        dashboard_url = reverse("courses:student_dashboard")
        response = self.client.post(
            f"{dashboard_url}?section=events",
            {
                "section": "events",
                "dashboard_action": "save_event",
                "edit_event": str(self.event.pk),
                "club": str(self.club.pk),
                "title": "Updated campus event",
                "description": self.event.description,
                "start_date": self.event.start_date.isoformat(),
                "end_date": self.event.end_date.isoformat(),
                "type_evenement": "onsite",
                "latitude": "36.8",
                "longitude": "10.1",
                "price_participation": "0",
                "nbr_participants": "10",
                "participants-TOTAL_FORMS": "1",
                "participants-INITIAL_FORMS": "0",
                "participants-MIN_NUM_FORMS": "0",
                "participants-MAX_NUM_FORMS": "1000",
                "participants-0-participant": "",
                "participants-0-DELETE": "",
            },
        )
        self.assertRedirects(response, f"{dashboard_url}?section=events")
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, "Updated campus event")

        response = self.client.post(
            f"{dashboard_url}?section=events",
            {
                "section": "events",
                "dashboard_action": "delete_event",
                "event_id": str(self.event.pk),
            },
        )
        self.assertRedirects(response, f"{dashboard_url}?section=events")
        self.assertFalse(Evenements.objects.filter(pk=self.event.pk).exists())

    def test_event_enrollment_redirects_to_same_dashboard_section_safely(self):
        self.client.force_login(self.attendee)
        dashboard_url = f"{reverse('courses:student_dashboard')}?section=events"

        response = self.client.post(
            reverse("events:enroll", args=[self.event.pk]),
            {"next": dashboard_url},
        )
        self.assertRedirects(response, dashboard_url)

        response = self.client.post(
            reverse("events:enroll", args=[self.event.pk]),
            {"next": "https://evil.example/"},
        )
        self.assertRedirects(response, reverse("events:liste"))

    def test_console_has_admin_only_club_event_and_discussion_sections(self):
        self.client.force_login(self.admin)
        dashboard = self.client.get(reverse("courses:admin_dashboard"))
        for name in ("admin_clubs", "admin_events", "admin_discussions"):
            self.assertContains(dashboard, reverse(f"courses:{name}"))
            self.assertEqual(self.client.get(reverse(f"courses:{name}")).status_code, 200)
        for name in (
            "admin_club_create",
            "admin_event_create",
            "admin_discussion_create",
        ):
            self.assertEqual(
                self.client.get(reverse(f"courses:{name}")).status_code,
                200,
            )

        self.client.force_login(self.attendee)
        response = self.client.get(reverse("courses:admin_clubs"))
        self.assertRedirects(
            response,
            reverse("courses:student_dashboard"),
            fetch_redirect_response=False,
        )

    def test_console_can_create_moderate_edit_and_delete_clubs(self):
        self.client.force_login(self.admin)
        club_list_url = reverse("courses:admin_clubs")
        create_url = reverse("courses:admin_club_create")
        club_data = {
            "name": "Console Arts",
            "description": "Arts on campus",
            "Active": "on",
            "field_club": "Arts",
            "membership_fee": "0",
            "free_club": "on",
            "board-TOTAL_FORMS": "1",
            "board-INITIAL_FORMS": "0",
            "board-MIN_NUM_FORMS": "0",
            "board-MAX_NUM_FORMS": "1000",
            "board-0-id": "",
            "board-0-member": "",
            "board-0-board_role": "",
            "board-0-DELETE": "",
        }
        response = self.client.post(create_url, club_data)
        self.assertRedirects(response, club_list_url)
        club = Clubs.objects.get(name="Console Arts")

        response = self.client.post(
            reverse("courses:admin_club_status", args=[club.pk]),
            {"status": "rejected", "reasons_not_accepted": "Needs revision"},
        )
        self.assertRedirects(response, club_list_url)
        club.refresh_from_db()
        self.assertEqual(club.status, "rejected")
        self.assertFalse(club.Active)

        response = self.client.post(
            reverse("courses:admin_club_status", args=[club.pk]),
            {"status": "accepted"},
        )
        self.assertRedirects(response, club_list_url)
        club.refresh_from_db()
        self.assertTrue(club.accepted)
        self.assertTrue(club.Active)

        club_data.update(name="Console Arts Updated")
        response = self.client.post(
            reverse("courses:admin_club_edit", args=[club.pk]),
            club_data,
        )
        self.assertRedirects(response, club_list_url)
        club.refresh_from_db()
        self.assertEqual(club.name, "Console Arts Updated")

        response = self.client.post(
            reverse("courses:admin_club_delete", args=[club.pk])
        )
        self.assertRedirects(response, club_list_url)
        self.assertFalse(Clubs.objects.filter(pk=club.pk).exists())
        self.assertTrue(Clubs.objects.filter(pk=self.club.pk).exists())

    def test_console_can_create_edit_and_delete_events_and_discussions(self):
        self.client.force_login(self.admin)
        events_url = reverse("courses:admin_events")
        event_data = {
            "club": str(self.club.pk),
            "title": "Console event",
            "description": "Managed in the console",
            "start_date": timezone.localdate().isoformat(),
            "end_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            "type_evenement": "onsite",
            "latitude": "36.8",
            "longitude": "10.1",
            "price_participation": "0",
            "nbr_participants": "20",
            "participants": [str(self.attendee.pk)],
        }
        response = self.client.post(reverse("courses:admin_event_create"), event_data)
        self.assertRedirects(response, events_url)
        event = Evenements.objects.get(title="Console event")
        self.assertTrue(event.participants.filter(pk=self.attendee.pk).exists())

        event_data["title"] = "Updated console event"
        response = self.client.post(
            reverse("courses:admin_event_edit", args=[event.pk]),
            event_data,
        )
        self.assertRedirects(response, events_url)
        event.refresh_from_db()
        self.assertEqual(event.title, "Updated console event")

        discussion_url = reverse("courses:admin_discussions")
        response = self.client.post(
            reverse("courses:admin_discussion_create"),
            {"event": str(event.pk), "parent": "", "body": "Console message"},
        )
        self.assertRedirects(response, discussion_url)
        discussion = Discussions.objects.get(body="Console message")
        self.assertEqual(discussion.author, self.admin)

        response = self.client.post(
            reverse("courses:admin_discussion_edit", args=[discussion.pk]),
            {"event": str(event.pk), "parent": "", "body": "Updated console message"},
        )
        self.assertRedirects(response, discussion_url)
        discussion.refresh_from_db()
        self.assertEqual(discussion.body, "Updated console message")

        response = self.client.post(
            reverse("courses:admin_discussion_delete", args=[discussion.pk])
        )
        self.assertRedirects(response, discussion_url)
        self.assertFalse(Discussions.objects.filter(pk=discussion.pk).exists())

        response = self.client.post(
            reverse("courses:admin_event_delete", args=[event.pk])
        )
        self.assertRedirects(response, events_url)
        self.assertFalse(Evenements.objects.filter(pk=event.pk).exists())

    def test_only_comment_author_can_edit_or_delete_comment(self):
        self.event.participants.add(self.attendee)
        comment = Discussions.objects.create(
            event=self.event,
            author=self.attendee,
            body="Original comment",
        )
        edit_url = reverse(
            "events:discussion-edit",
            args=[self.event.pk, comment.pk],
        )
        delete_url = reverse(
            "events:discussion-delete",
            args=[self.event.pk, comment.pk],
        )

        self.client.force_login(self.chair)
        self.assertEqual(self.client.get(edit_url).status_code, 404)
        self.assertEqual(self.client.get(delete_url).status_code, 404)

        self.client.force_login(self.attendee)
        discussion_url = reverse("events:discussion", args=[self.event.pk])
        self.assertContains(self.client.get(discussion_url), "Modifier")
        self.assertRedirects(
            self.client.post(edit_url, {"body": "Updated comment"}),
            discussion_url,
        )
        comment.refresh_from_db()
        self.assertEqual(comment.body, "Updated comment")

        self.assertRedirects(
            self.client.post(delete_url),
            discussion_url,
        )
        self.assertFalse(Discussions.objects.filter(pk=comment.pk).exists())
