from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Clubs, ClubsMembersBoard


class ClubStatusAccessTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.chair = user_model.objects.create_user(
            username="chair",
            password="test-password-123",
            specialite="1A",
        )
        self.other_user = user_model.objects.create_user(
            username="other",
            password="test-password-123",
            specialite="1A",
        )
        self.club = Clubs.objects.create(
            name="Robotics",
            description="Robotics club",
            Active=True,
            accepted=False,
        )
        ClubsMembersBoard.objects.create(
            club=self.club,
            member=self.chair,
            board_role="chair",
        )

    def test_only_active_clubs_are_listed_and_pending_clubs_have_no_actions(self):
        inactive_club = Clubs.objects.create(
            name="Inactive",
            description="Hidden club",
            Active=False,
        )
        self.client.force_login(self.chair)

        response = self.client.get(reverse("clubs:liste"))

        self.assertContains(response, "Robotics")
        self.assertContains(response, "Pending")
        self.assertNotContains(response, "Inactive")
        self.assertNotContains(
            response,
            reverse("clubs:update", args=[self.club.pk]),
        )
        self.assertEqual(
            self.client.get(reverse("clubs:update", args=[inactive_club.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("clubs:delete", args=[inactive_club.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("clubs:update", args=[self.club.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("clubs:delete", args=[self.club.pk])).status_code,
            404,
        )

    def test_only_chair_can_manage_accepted_club(self):
        self.club.accepted = True
        self.club.save(update_fields=["accepted"])
        self.client.force_login(self.chair)

        list_response = self.client.get(reverse("clubs:liste"))
        self.assertContains(list_response, "Accepted")
        self.assertContains(
            list_response,
            reverse("clubs:update", args=[self.club.pk]),
        )
        self.assertContains(
            list_response,
            reverse("clubs:delete", args=[self.club.pk]),
        )
        self.assertEqual(
            self.client.get(reverse("clubs:update", args=[self.club.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("clubs:delete", args=[self.club.pk])).status_code,
            200,
        )

        self.client.force_login(self.other_user)
        self.assertNotContains(
            self.client.get(reverse("clubs:liste")),
            reverse("clubs:update", args=[self.club.pk]),
        )
        self.assertEqual(
            self.client.get(reverse("clubs:update", args=[self.club.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("clubs:delete", args=[self.club.pk])).status_code,
            404,
        )

    def test_rejected_inactive_club_is_listed_with_reason_and_owner_actions(self):
        self.club.status = "rejected"
        self.club.reasons_not_accepted = "The proposal needs more details."
        self.club.save()
        self.client.force_login(self.chair)

        response = self.client.get(reverse("clubs:liste"))

        self.assertContains(response, "Rejected")
        self.assertContains(response, "The proposal needs more details.")
        self.assertNotContains(
            response,
            reverse("clubs:update", args=[self.club.pk]),
        )
        self.assertContains(
            response,
            reverse("clubs:delete", args=[self.club.pk]),
        )
        self.assertContains(
            response,
            reverse("clubs:appeal", args=[self.club.pk]),
        )
        self.assertEqual(
            self.client.get(reverse("clubs:delete", args=[self.club.pk])).status_code,
            200,
        )

    def test_only_chair_can_appeal_and_appeal_returns_club_to_pending(self):
        self.club.status = "rejected"
        self.club.reasons_not_accepted = "The proposal needs more details."
        self.club.save()
        appeal_url = reverse("clubs:appeal", args=[self.club.pk])

        self.client.force_login(self.other_user)
        self.assertEqual(self.client.post(appeal_url).status_code, 404)

        self.client.force_login(self.chair)
        response = self.client.post(appeal_url, {"appealing_owner": "Please review."})

        self.assertRedirects(response, reverse("clubs:liste"))
        self.club.refresh_from_db()
        self.assertEqual(self.club.status, "pending")
        self.assertFalse(self.club.accepted)
        self.assertTrue(self.club.Active)
        self.assertEqual(
            self.club.reasons_not_accepted,
            "The proposal needs more details.",
        )
        self.assertEqual(self.club.appealing_owner, "Please review.")

    def test_appeal_requires_a_message(self):
        self.club.status = "rejected"
        self.club.reasons_not_accepted = "The proposal needs more details."
        self.club.save()
        self.client.force_login(self.chair)

        response = self.client.post(
            reverse("clubs:appeal", args=[self.club.pk]),
            {"appealing_owner": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required")
        self.club.refresh_from_db()
        self.assertEqual(self.club.status, "rejected")
