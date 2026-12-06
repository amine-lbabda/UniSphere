from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory
from django.test import TestCase
from django.urls import reverse

from .admin import ClubsAdmin
from .models import ClubMembership, Clubs, ClubsMembersBoard


class ClubStatusAccessTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.chair = user_model.objects.create_user(
            username="chair",
            password="test-password-123",
        )
        self.other_user = user_model.objects.create_user(
            username="other",
            password="test-password-123",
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

    def test_homepage_lists_and_joins_free_clubs(self):
        self.club.status = "accepted"
        self.club.accepted = True
        self.club.free_club = True
        self.club.save()
        self.client.force_login(self.other_user)

        response = self.client.get(reverse("courses:front_home"))

        self.assertContains(response, self.club.name)
        self.assertContains(response, reverse("clubs:join", args=[self.club.pk]))
        response = self.client.post(reverse("clubs:join", args=[self.club.pk]))

        self.assertRedirects(response, reverse("courses:front_home") + "#clubs")
        self.assertTrue(
            ClubMembership.objects.filter(
                club=self.club,
                member=self.other_user,
            ).exists()
        )

        self.client.post(reverse("clubs:join", args=[self.club.pk]))
        self.assertEqual(
            ClubMembership.objects.filter(
                club=self.club,
                member=self.other_user,
            ).count(),
            1,
        )

    def test_board_members_are_not_offered_or_granted_regular_membership(self):
        self.club.status = "accepted"
        self.club.accepted = True
        self.club.free_club = True
        self.club.save()
        self.client.force_login(self.chair)

        response = self.client.get(reverse("courses:front_home"))

        self.assertContains(response, "Vous êtes membre")
        self.assertNotContains(response, reverse("clubs:join", args=[self.club.pk]))
        self.client.post(reverse("clubs:join", args=[self.club.pk]))

        self.assertFalse(ClubMembership.objects.filter(club=self.club).exists())

    def test_paid_club_join_is_not_available_without_payment(self):
        self.club.status = "accepted"
        self.club.accepted = True
        self.club.membership_fee = 25
        self.club.save()
        self.client.force_login(self.other_user)

        response = self.client.get(reverse("courses:front_home"))

        self.assertContains(response, "Adhésion payante indisponible")
        self.assertNotContains(response, reverse("clubs:join", args=[self.club.pk]))
        self.client.post(reverse("clubs:join", args=[self.club.pk]))

        self.assertFalse(ClubMembership.objects.filter(club=self.club).exists())

    def test_only_active_clubs_are_listed_and_pending_clubs_have_no_actions(self):
        inactive_club = Clubs.objects.create(
            name="Inactive",
            description="Hidden club",
            Active=False,
        )
        self.client.force_login(self.chair)

        response = self.client.get(reverse("clubs:liste"))

        self.assertContains(response, "Robotics")
        self.assertContains(response, "En attente")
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
        self.assertContains(list_response, "Accepté")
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

        self.assertContains(response, "Refusé")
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
        self.assertContains(response, "Ce champ est obligatoire.")
        self.club.refresh_from_db()
        self.assertEqual(self.club.status, "rejected")

    def test_admin_accept_action_sets_the_valid_status(self):
        model_admin = ClubsAdmin(Clubs, AdminSite())

        with patch.object(model_admin, "message_user"):
            model_admin.set_clubs_to_accepted(
                RequestFactory().post("/admin/ClubsApp/clubs/"),
                Clubs.objects.filter(pk=self.club.pk),
            )

        self.club.refresh_from_db()
        self.assertTrue(self.club.accepted)
        self.assertEqual(self.club.status, "accepted")
