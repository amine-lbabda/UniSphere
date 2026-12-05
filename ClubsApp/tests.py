from django.test import TestCase
from django.contrib.auth import get_user_model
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
