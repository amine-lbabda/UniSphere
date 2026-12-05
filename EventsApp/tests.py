from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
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
            specialite="1A",
        )
        self.attendee = user_model.objects.create_user(
            username="attendee",
            password="test-password-123",
            specialite="1A",
        )
        self.admin = user_model.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="test-password-123",
            specialite="1A",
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

        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("events:update", args=[self.event.pk])).status_code,
            200,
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

    def test_paid_event_cannot_be_enrolled_without_payment(self):
        paid_event = self.create_event(title="Paid event", paid_event=True)
        self.client.force_login(self.attendee)

        self.client.post(reverse("events:enroll", args=[paid_event.pk]))

        self.assertFalse(
            paid_event.participants.filter(pk=self.attendee.pk).exists()
        )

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
