import io
import re
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import intelligence
from .models import (
    LoginHistory,
    Notification,
    Quiz,
    QuizAttempt,
    RolePermission,
    UserActivity,
    UserProfile,
)
from .permissions import has_perm


class UserManagementFeaturesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.admin = User.objects.get(username="admin")
        cls.teacher = User.objects.get(username="enseignant")
        cls.student = User.objects.get(username="etudiant1")

    def _attempt(self, user, quiz, score):
        return QuizAttempt.objects.create(
            quiz=quiz, student=user, score=score, passed=score >= quiz.passing_score
        )

    # ─── Historique des connexions ────────────────────────

    def test_login_success_and_failure_are_recorded(self):
        self.client.post(
            reverse("login"),
            {"username": "etudiant1", "password": "wrong", "account_type": "student"},
        )
        self.assertTrue(
            LoginHistory.objects.filter(
                username="etudiant1", event=LoginHistory.Event.FAILED
            ).exists()
        )
        self.client.post(
            reverse("login"),
            {"username": "etudiant1", "password": "etu2024", "account_type": "student"},
        )
        self.assertTrue(
            LoginHistory.objects.filter(
                user=self.student, event=LoginHistory.Event.LOGIN
            ).exists()
        )
        self.client.post(reverse("logout"))
        self.assertTrue(
            LoginHistory.objects.filter(
                user=self.student, event=LoginHistory.Event.LOGOUT
            ).exists()
        )

    def test_deactivated_account_login_is_recorded_as_failed(self):
        self.student.is_active = False
        self.student.save()
        self.client.post(
            reverse("login"),
            {"username": "etudiant1", "password": "etu2024", "account_type": "student"},
        )
        self.assertTrue(
            LoginHistory.objects.filter(
                user=self.student, event=LoginHistory.Event.FAILED
            ).exists()
        )

    # ─── Suivi d'activité ─────────────────────────────────

    def test_activity_is_tracked(self):
        self.client.force_login(self.student)
        self.client.get(reverse("courses:student_dashboard"))
        self.assertTrue(UserActivity.objects.filter(user=self.student).exists())

    # ─── Pages ────────────────────────────────────────────

    def test_admin_pages_render(self):
        self.client.force_login(self.admin)
        for name in (
            "admin_dashboard",
            "admin_users",
            "admin_login_history",
            "admin_permissions",
            "admin_inactive_users",
        ):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(f"courses:{name}")).status_code, 200)
        r = self.client.get(reverse("courses:admin_user_detail", args=[self.student.pk]))
        self.assertContains(r, "Besoin d’accompagnement")
        r = self.client.get(
            reverse("courses:admin_users"), {"status": "never", "level": "1A", "sort": "name"}
        )
        self.assertEqual(r.status_code, 200)

    def test_student_pages_render(self):
        quiz = Quiz.objects.filter(course__level="1A", is_published=True).first()
        if quiz:
            self._attempt(self.student, quiz, 40)
        self.client.force_login(self.student)
        for name in ("student_matching", "pair_list"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(f"courses:{name}")).status_code, 200)

    def test_teacher_pages_render(self):
        self.client.force_login(self.teacher)
        for name in ("back_students", "back_support"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(f"courses:{name}")).status_code, 200)

    def test_student_cannot_access_admin_pages(self):
        self.client.force_login(self.student)
        r = self.client.get(reverse("courses:admin_permissions"))
        self.assertEqual(r.status_code, 302)

    # ─── Permissions ──────────────────────────────────────

    def test_permission_matrix_controls_access(self):
        self.assertTrue(has_perm(self.student, "use_matching"))
        self.client.force_login(self.admin)
        # Enregistre la matrice sans cocher use_matching pour les étudiants.
        data = {"student__use_assistant": "on"}
        self.client.post(reverse("courses:admin_permissions"), data)
        self.assertFalse(
            RolePermission.objects.get(role="student", codename="use_matching").allowed
        )
        self.assertFalse(has_perm(self.student, "use_matching"))
        self.client.force_login(self.student)
        r = self.client.get(reverse("courses:student_matching"))
        self.assertEqual(r.status_code, 302)
        # L'admin ne peut jamais perdre la gestion des permissions.
        self.assertTrue(has_perm(self.admin, "manage_permissions"))

    # ─── Comptes inactifs ─────────────────────────────────

    def test_inactive_detection_and_bulk_deactivate(self):
        User = get_user_model()
        User.objects.filter(pk=self.student.pk).update(
            last_login=timezone.now() - timedelta(days=60)
        )
        ids = [r["user"].pk for r in intelligence.inactive_accounts(days=30)]
        self.assertIn(self.student.pk, ids)
        self.client.force_login(self.admin)
        self.client.post(
            reverse("courses:admin_inactive_users"),
            {"users": [self.student.pk], "action": "deactivate"},
        )
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)

    # ─── Intelligence ─────────────────────────────────────

    def test_support_detection(self):
        quiz = Quiz.objects.filter(course__level="1A", is_published=True).first()
        self.assertIsNotNone(quiz)
        self._attempt(self.student, quiz, 30)
        self._attempt(self.student, quiz, 35)
        assessment = intelligence.support_assessment(self.student)
        self.assertTrue(assessment["needs_support"])
        self.assertTrue(any("Moyenne faible" in r for r in assessment["reasons"]))

    def test_matching_scores_complementary_students(self):
        User = get_user_model()
        peer = User.objects.create_user("peer1a", password="x" * 10)
        peer.profile.academic_level = "1A"
        peer.profile.interests = "IA, Web"
        peer.profile.save()
        me = self.student.profile
        me.interests = "IA"
        me.save()
        quiz = Quiz.objects.filter(course__level="1A", is_published=True).first()
        self._attempt(self.student, quiz, 30)
        self._attempt(peer, quiz, 95)
        matches = intelligence.match_students(self.student)
        top = next(m for m in matches if m["user"] == peer)
        self.assertEqual(top["kind"], "Binôme d’entraide")
        self.assertIn("ia", top["common"])

    def test_matching_and_invites_stay_within_the_same_class(self):
        from .models import StudyPair

        User = get_user_model()
        same = User.objects.create_user("peer_same", password="x" * 10)
        same.profile.academic_level = self.student.profile.academic_level
        same.profile.save()
        other = User.objects.create_user("peer_other", password="x" * 10)
        other.profile.academic_level = "2A" if self.student.profile.academic_level != "2A" else "1A"
        other.profile.save()
        found = [m["user"] for m in intelligence.match_students(self.student, limit=50)]
        self.assertIn(same, found)
        self.assertNotIn(other, found)
        self.client.force_login(self.student)
        self.client.post(reverse("courses:pair_invite", args=[other.pk]))
        self.assertFalse(StudyPair.objects.filter(invitee=other).exists())
        self.client.post(reverse("courses:pair_invite", args=[same.pk]))
        self.assertTrue(StudyPair.objects.filter(invitee=same).exists())

    def test_support_contact_sends_notification(self):
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("courses:support_contact", args=[self.student.pk]),
            {"next": "https://evil.example.com/"},
        )
        self.assertTrue(Notification.objects.filter(recipient=self.student).exists())

    # ─── Assistant ────────────────────────────────────────

    def test_assistant_answers_by_role(self):
        self.client.force_login(self.student)
        r = self.client.post(
            reverse("courses:assistant_ask"),
            data=json.dumps({"q": "où sont mes quiz ?"}),
            content_type="application/json",
        )
        self.assertEqual(r.json()["links"][0]["url"], reverse("courses:student_quizzes"))
        self.client.force_login(self.admin)
        r = self.client.post(
            reverse("courses:assistant_ask"),
            data=json.dumps({"q": "gérer les permissions"}),
            content_type="application/json",
        )
        self.assertEqual(r.json()["links"][0]["url"], reverse("courses:admin_permissions"))

    def test_profile_edit_saves_skills(self):
        self.client.force_login(self.student)
        self.client.post(
            reverse("courses:profile_edit"),
            {
                "first_name": "A",
                "last_name": "B",
                "email": self.student.email or "etudiant1@esprit.tn",
                "skills": "Python, SQL, python",
                "interests": "IA",
            },
        )
        p = UserProfile.objects.get(user=self.student)
        self.assertEqual(p.skill_list, ["Python", "SQL"])


@override_settings(SITE_URL="")  # liens construits sur le serveur de test, quel que soit le .env
class AuthenticationFeaturesTests(TestCase):
    """Mot de passe oublié + connexion par caméra."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.student = User.objects.create_user(
            "etu_face", email="etu.face@esprit.tn", password="Ancien@2024"
        )
        cls.student.profile.role = UserProfile.Role.STUDENT
        cls.student.profile.save()
        cls.admin = User.objects.create_superuser("root", "root@x.tn", "Root@2024")

    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    @staticmethod
    def _vec(base=0.1, noise=0.0):
        return [base + (noise if i % 2 else -noise) for i in range(128)]

    # ─── Mot de passe oublié ──────────────────────────────

    def test_password_reset_full_flow(self):
        import re

        from django.core import mail

        r = self.client.post(reverse("password_reset"), {"email": "etu.face@esprit.tn"})
        self.assertRedirects(r, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Réinitialisation", mail.outbox[0].subject)
        link = re.search(r"http://testserver(/reinitialiser/\S+/)", mail.outbox[0].body).group(1)
        r = self.client.get(link, follow=True)  # Django redirige vers /set-password/
        self.assertContains(r, "Nouveau mot de passe")
        r = self.client.post(
            r.redirect_chain[-1][0],
            {"new_password1": "Nouveau@2025x", "new_password2": "Nouveau@2025x"},
        )
        self.assertRedirects(r, reverse("password_reset_complete"))
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("Nouveau@2025x"))

    def test_password_reset_unknown_email_sends_nothing_but_same_page(self):
        from django.core import mail

        r = self.client.post(reverse("password_reset"), {"email": "inconnu@esprit.tn"})
        self.assertRedirects(r, reverse("password_reset_done"))  # pas de fuite d'info
        self.assertEqual(len(mail.outbox), 0)

    def test_login_page_has_new_links(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, reverse("password_reset"))
        self.assertContains(r, reverse("face_login"))

    # ─── Connexion par caméra ─────────────────────────────

    def _enroll(self, base=0.1):
        self.client.force_login(self.student)
        r = self.client.post(
            reverse("courses:face_enroll"),
            data=json.dumps({"descriptors": [self._vec(base, n) for n in (0.0, 0.01, 0.02)]}),
            content_type="application/json",
        )
        self.client.logout()
        return r

    def _face_login(self, username, vec):
        return self.client.post(
            reverse("face_login"),
            data=json.dumps({"username": username, "descriptor": vec}),
            content_type="application/json",
        )

    def test_enroll_then_face_login_succeeds(self):
        self.assertTrue(self._enroll().json()["ok"])
        self.assertTrue(UserProfile.objects.get(user=self.student).face_login_enabled)
        r = self._face_login("etu_face", self._vec(0.1, 0.005))
        self.assertTrue(r.json()["ok"])
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.student.pk)
        self.assertTrue(
            LoginHistory.objects.filter(user=self.student, event=LoginHistory.Event.LOGIN).exists()
        )

    def test_face_login_rejects_other_face_and_logs_failure(self):
        self._enroll()
        r = self._face_login("etu_face", self._vec(0.3))
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(
            LoginHistory.objects.filter(user=self.student, event=LoginHistory.Event.FAILED).exists()
        )

    def test_face_login_locks_after_repeated_failures(self):
        self._enroll()
        for _ in range(5):
            self._face_login("etu_face", self._vec(0.3))
        r = self._face_login("etu_face", self._vec(0.1))  # bon visage mais bloqué
        self.assertEqual(r.status_code, 429)

    def test_face_login_refused_for_deactivated_account(self):
        self._enroll()
        self.student.is_active = False
        self.student.save()
        r = self._face_login("etu_face", self._vec(0.1))
        self.assertEqual(r.status_code, 403)

    def test_enroll_rejects_inconsistent_captures(self):
        self.client.force_login(self.student)
        r = self.client.post(
            reverse("courses:face_enroll"),
            data=json.dumps({"descriptors": [self._vec(0.1), self._vec(0.1), self._vec(0.4)]}),
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 400)

    def test_face_login_not_available_for_admin(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("courses:face_enroll"))
        self.assertRedirects(r, reverse("courses:profile"))

    def test_disable_face_login(self):
        self._enroll()
        self.client.force_login(self.student)
        self.client.post(reverse("courses:face_disable"))
        self.assertFalse(UserProfile.objects.get(user=self.student).face_login_enabled)

    def test_pages_render(self):
        self.assertEqual(self.client.get(reverse("face_login")).status_code, 200)
        self.assertEqual(self.client.get(reverse("password_reset")).status_code, 200)
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse("courses:profile")), "Connexion par caméra")
        self.assertEqual(self.client.get(reverse("courses:face_enroll")).status_code, 200)


@override_settings(SITE_URL="")  # liens construits sur le serveur de test, quel que soit le .env
class StudentSignupTests(TestCase):
    """Inscription : sexe, identifiant ESPRIT, Face ID, vérification de l'email."""

    @staticmethod
    def _faces(base=0.1):
        return json.dumps([[base + n * (1 if i % 2 else -1) for i in range(128)] for n in (0, 0.01, 0.02)])

    def _data(self, **over):
        data = {
            "first_name": "Asma",
            "last_name": "Test",
            "username": "345jft7894",
            "gender": "F",
            "email": "asma.test@esprit.tn",
            "filiere": "info",
            "academic_level": "1A",
            "password1": "Secret@2025x",
            "password2": "Secret@2025x",
            "face_descriptors": self._faces(),
        }
        data.update(over)
        return data

    def _link(self, message):
        import re

        return re.search(r"http://testserver(/inscription/confirmer/\S+/)", message.body).group(1)

    def test_account_created_only_after_email_confirmation(self):
        from django.core import mail

        from .models import PendingRegistration

        r = self.client.post(reverse("courses:signup"), self._data())
        self.assertRedirects(r, reverse("verification_sent"))
        # Aucun compte tant que l'email n'est pas confirmé
        self.assertFalse(get_user_model().objects.filter(username="345JFT7894").exists())
        self.assertTrue(PendingRegistration.objects.filter(email="asma.test@esprit.tn").exists())
        self.assertEqual(mail.outbox[0].to, ["asma.test@esprit.tn"])
        r = self.client.get(reverse("verification_sent"))
        self.assertNotContains(r, "lien de test")
        self.assertNotContains(r, "Aucun serveur email")

        # Clic sur le lien : le compte est créé et l'étudiant connecté
        link = self._link(mail.outbox[0])
        r = self.client.get(link)
        self.assertRedirects(r, reverse("courses:student_dashboard"))
        user = get_user_model().objects.get(username="345JFT7894")
        self.assertEqual(user.profile.gender, "F")
        self.assertTrue(user.profile.email_verified)
        self.assertTrue(user.profile.face_login_enabled)
        self.assertTrue(user.check_password("Secret@2025x"))
        self.assertFalse(PendingRegistration.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(link).status_code, 400)  # lien à usage unique

        r = self.client.post(
            reverse("login"),
            {"username": "345JFT7894", "password": "Secret@2025x", "account_type": "student"},
        )
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_site_url_auto_uses_current_lan_ip(self):
        from unittest import mock

        from django.core import mail

        from . import security

        with override_settings(SITE_URL="auto"), mock.patch.object(
            security, "_lan_ip", return_value="192.168.1.16"
        ):
            self.client.post(reverse("courses:signup"), self._data(), HTTP_HOST="localhost:8000")
            # Le Wi-Fi change : le lien suivant suit la nouvelle adresse
            security._lan_ip.return_value = "10.0.0.42"
            self.client.post(reverse("resend_verification"), {"email": "asma.test@esprit.tn"},
                             HTTP_HOST="127.0.0.1:8000")
        self.assertIn("http://192.168.1.16:8000/inscription/confirmer/", mail.outbox[0].body)
        self.assertIn("http://10.0.0.42:8000/inscription/confirmer/", mail.outbox[1].body)
        self.assertEqual(security.email_base("http", "unisphere.tn"), "http://unisphere.tn")
        with override_settings(SITE_URL="https://uni.example.com/"):
            self.assertEqual(security.email_base("http", "localhost:8000"), "https://uni.example.com")

    def test_earlier_link_still_works_after_double_submit(self):
        from django.core import mail

        self.client.post(reverse("courses:signup"), self._data())
        self.client.post(reverse("courses:signup"), self._data())  # double clic
        self.assertEqual(len(mail.outbox), 2)
        first, second = self._link(mail.outbox[0]), self._link(mail.outbox[1])
        self.assertNotEqual(first, second)
        r = self.client.get(first)  # l'utilisateur ouvre le PREMIER email
        self.assertRedirects(r, reverse("courses:student_dashboard"))
        self.assertTrue(get_user_model().objects.filter(username="345JFT7894").exists())
        self.client.logout()
        self.assertEqual(self.client.get(second).status_code, 400)  # usage unique

    def test_earlier_link_still_works_after_resend(self):
        from django.core import mail

        self.client.post(reverse("courses:signup"), self._data())
        self.client.post(reverse("resend_verification"), {"email": "asma.test@esprit.tn"})
        self.assertEqual(len(mail.outbox), 2)
        r = self.client.get(self._link(mail.outbox[0]))
        self.assertRedirects(r, reverse("courses:student_dashboard"))

    def test_expired_link_creates_nothing(self):
        from datetime import timedelta

        from django.core import mail

        from .models import PendingRegistration

        self.client.post(reverse("courses:signup"), self._data())
        PendingRegistration.objects.update(created_at=timezone.now() - timedelta(hours=2))
        r = self.client.get(self._link(mail.outbox[0]))
        self.assertEqual(r.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(username="345JFT7894").exists())

    def test_legacy_unverified_account_cannot_login(self):
        user = get_user_model().objects.create_user("old", "old@esprit.tn", "Secret@2025x")
        user.profile.email_verified = False
        user.profile.save()
        r = self.client.post(
            reverse("login"),
            {"username": "old", "password": "Secret@2025x", "account_type": "student"},
        )
        self.assertContains(r, "pas encore confirmée")

    def test_username_must_match_gender(self):
        r = self.client.post(reverse("courses:signup"), self._data(username="345JMT7894"))
        self.assertContains(r, "doit contenir JFT")
        r = self.client.post(
            reverse("courses:signup"), self._data(username="123JFT4567", gender="M")
        )
        self.assertContains(r, "doit contenir JMT")

    def test_username_format_is_enforced(self):
        for bad in ("admin", "12JFT4567", "123JFT456", "123JXT4567", "123JFT45678"):
            with self.subTest(username=bad):
                r = self.client.post(reverse("courses:signup"), self._data(username=bad))
                self.assertContains(r, "Format invalide")

    def test_face_is_optional_and_account_created_without_face(self):
        from django.core import mail

        r = self.client.post(reverse("courses:signup"), self._data(face_descriptors=""))
        self.assertRedirects(r, reverse("verification_sent"))
        self.client.get(self._link(mail.outbox[0]))
        profile = UserProfile.objects.get(user__username="345JFT7894")
        self.assertFalse(profile.face_login_enabled)

    def test_face_must_be_unique(self):
        self.client.post(reverse("courses:signup"), self._data())
        r = self.client.post(
            reverse("courses:signup"),
            self._data(username="111JFT2222", email="autre@esprit.tn"),
        )
        self.assertContains(r, "déjà associé à une autre inscription")

    def test_resend_gives_new_working_link(self):
        from django.core import mail

        self.client.post(reverse("courses:signup"), self._data())
        first = self._link(mail.outbox[0])
        mail.outbox.clear()
        self.client.post(reverse("resend_verification"), {"email": "asma.test@esprit.tn"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotEqual(first, self._link(mail.outbox[0]))
        self.client.get(self._link(mail.outbox[0]))
        self.assertTrue(get_user_model().objects.filter(username="345JFT7894").exists())
        self.client.logout()
        self.assertEqual(self.client.get(first).status_code, 400)  # compte déjà créé : usage unique


class FaceEnrollmentRobustnessTests(TestCase):
    def test_one_bad_capture_is_ignored(self):
        from .face import build_enrollment

        good = [[0.1 + n * (1 if i % 2 else -1) for i in range(128)] for n in (0, 0.01, 0.02, 0.015)]
        bad = [0.4] * 128
        signature = build_enrollment(good + [bad])
        self.assertAlmostEqual(signature[0], 0.1 - 0.01125, places=4)

    def test_mostly_inconsistent_captures_are_rejected(self):
        from .face import FaceError, build_enrollment

        vecs = [[v] * 128 for v in (0.1, 0.3, 0.5, 0.7, 0.9)]
        with self.assertRaises(FaceError):
            build_enrollment(vecs)


class StudyPairSpaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.a = User.objects.get(username="etudiant1")
        cls.b = User.objects.get(username="etudiant2")
        cls.c = User.objects.get(username="etudiant3")
        # Les binômes se forment dans la même classe : on aligne les niveaux.
        for u in (cls.b,) + ((cls.c,) if hasattr(cls, "c") else ()):
            u.profile.academic_level = cls.a.profile.academic_level
            u.profile.save()

    def _invite(self):
        from .models import StudyPair

        self.client.force_login(self.a)
        self.client.post(reverse("courses:pair_invite", args=[self.b.pk]))
        return StudyPair.objects.get(inviter=self.a, invitee=self.b)

    def _accept(self, pair):
        self.client.force_login(self.b)
        self.client.post(reverse("courses:pair_respond", args=[pair.pk]), {"action": "accept"})
        pair.refresh_from_db()
        return pair

    def test_invite_notifies_with_link_to_space(self):
        pair = self._invite()
        notif = Notification.objects.filter(recipient=self.b).latest("created_at")
        self.assertEqual(notif.link, reverse("courses:pair_space", args=[pair.pk]))
        # « Ouvrir » la notification mène à l'espace
        self.client.force_login(self.b)
        r = self.client.post(reverse("courses:front_notification_read", args=[notif.pk]))
        self.assertRedirects(r, notif.link)
        self.assertContains(self.client.get(notif.link), "Accepter")

    def test_second_invite_reuses_existing_pair(self):
        from .models import StudyPair

        self._invite()
        self.client.post(reverse("courses:pair_invite", args=[self.b.pk]))
        self.client.force_login(self.b)
        self.client.post(reverse("courses:pair_invite", args=[self.a.pk]))
        self.assertEqual(StudyPair.objects.count(), 1)

    def test_only_members_can_open_space(self):
        pair = self._invite()
        self.client.force_login(self.c)
        self.assertEqual(self.client.get(reverse("courses:pair_space", args=[pair.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("courses:pair_chat", args=[pair.pk])).status_code, 404)

    def test_tools_locked_until_accepted(self):
        pair = self._invite()
        self.client.post(reverse("courses:pair_task_add", args=[pair.pk]), {"title": "x"})
        self.assertFalse(pair.tasks.exists())

    def test_accept_then_use_workspace(self):
        pair = self._accept(self._invite())
        self.assertTrue(pair.is_active)
        self.assertTrue(Notification.objects.filter(recipient=self.a, title__contains="accepté").exists())

        # Discussion
        r = self.client.post(reverse("courses:pair_chat", args=[pair.pk]), {"text": "Salut !"})
        self.assertEqual(r.json()["messages"][0]["text"], "Salut !")
        self.client.force_login(self.a)
        data = self.client.get(reverse("courses:pair_chat", args=[pair.pk]) + "?after=0").json()
        self.assertFalse(data["messages"][0]["mine"])
        self.assertTrue(data["partner_online"])  # b vient d'utiliser l'espace

        # Google Meet : lien invalide refusé, lien valide partagé
        url = reverse("courses:pair_meet", args=[pair.pk])
        self.client.post(url, {"meet_link": "https://evil.example.com/x"})
        pair.refresh_from_db()
        self.assertEqual(pair.meet_link, "")
        self.client.post(url, {"meet_link": "https://meet.google.com/abc-defg-hij"})
        pair.refresh_from_db()
        self.assertEqual(pair.meet_link, "https://meet.google.com/abc-defg-hij")

        # Tâches
        self.client.post(
            reverse("courses:pair_task_add", args=[pair.pk]),
            {"title": "Réviser le chapitre 2", "assigned_to": self.b.pk},
        )
        task = pair.tasks.get()
        self.assertEqual(task.assigned_to, self.b)
        self.client.post(reverse("courses:pair_task_action", args=[pair.pk, task.pk]), {"action": "toggle"})
        task.refresh_from_db()
        self.assertTrue(task.done)

        # Séance planifiée
        when = (timezone.localtime() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(
            reverse("courses:pair_session_add", args=[pair.pk]),
            {"title": "Quiz", "starts_at": when, "duration": "60"},
        )
        self.assertEqual(pair.sessions.count(), 1)

        # Notes partagées
        self.client.post(reverse("courses:pair_notes", args=[pair.pk]), {"notes": "Plan"})
        pair.refresh_from_db()
        self.assertEqual(pair.notes, "Plan")

        page = self.client.get(reverse("courses:pair_space", args=[pair.pk]))
        self.assertContains(page, "Rejoindre la réunion")
        self.assertContains(page, "calendar.google.com")

    def test_end_pair_makes_space_read_only(self):
        pair = self._accept(self._invite())
        self.client.post(reverse("courses:pair_end", args=[pair.pk]))
        pair.refresh_from_db()
        self.assertEqual(pair.status, "ended")
        r = self.client.post(reverse("courses:pair_chat", args=[pair.pk]), {"text": "x"})
        self.assertEqual(r.status_code, 400)


class SettingsPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.a = User.objects.get(username="etudiant1")
        cls.b = User.objects.get(username="etudiant2")
        cls.teacher = User.objects.get(username="enseignant")
        cls.admin = User.objects.get(username="admin")
        # Les binômes se forment dans la même classe : on aligne les niveaux.
        for u in (cls.b,) + ((cls.c,) if hasattr(cls, "c") else ()):
            u.profile.academic_level = cls.a.profile.academic_level
            u.profile.save()

    def test_settings_page_renders_for_every_role(self):
        for u in (self.a, self.teacher, self.admin):
            with self.subTest(user=u.username):
                self.client.force_login(u)
                r = self.client.get(reverse("courses:settings"))
                self.assertContains(r, "Score de sécurité")
                self.assertContains(r, "Apparence")
        # Section binômes réservée aux étudiants
        self.assertNotContains(r, 'id="privacy"')

    def test_appearance_is_saved_and_applied(self):
        from .models import UserPreferences

        self.client.force_login(self.a)
        self.client.post(
            reverse("courses:settings"),
            {"section": "appearance", "theme": "auto", "accent": "rose", "text_size": "l", "reduce_motion": "on"},
        )
        prefs = UserPreferences.objects.get(user=self.a)
        self.assertEqual((prefs.theme, prefs.accent, prefs.text_size, prefs.reduce_motion), ("auto", "rose", "l", True))
        r = self.client.get(reverse("courses:student_dashboard"))
        self.assertContains(r, 'data-accent="rose"')
        self.assertContains(r, 'data-motion="reduce"')

    def test_invalid_appearance_values_are_ignored(self):
        from .models import UserPreferences

        self.client.force_login(self.a)
        self.client.post(reverse("courses:settings"), {"section": "appearance", "accent": "<script>"})
        self.assertEqual(UserPreferences.objects.get(user=self.a).accent, "indigo")

    def test_privacy_hides_from_matching_and_blocks_invites(self):
        from .models import StudyPair, UserPreferences

        self.client.force_login(self.b)
        self.client.post(
            reverse("courses:settings"),
            {"section": "privacy", "accept_pair_invites": "on", "slots": ["mon-ev", "bad-slot"]},
        )
        prefs = UserPreferences.objects.get(user=self.b)
        self.assertFalse(prefs.matching_visible)
        self.assertEqual(prefs.availability, ["mon-ev"])
        self.assertNotIn(self.b, [m["user"] for m in intelligence.match_students(self.a, limit=50)])

        prefs.matching_visible = True
        prefs.accept_pair_invites = False
        prefs.save()
        self.client.force_login(self.a)
        self.client.post(reverse("courses:pair_invite", args=[self.b.pk]))
        self.assertFalse(StudyPair.objects.exists())

    def test_shared_availability_boosts_matching(self):
        from .models import UserPreferences

        for u in (self.a, self.b):
            UserPreferences.objects.create(user=u, availability=["mon-ev", "wed-am"])
        peer = next(m for m in intelligence.match_students(self.a, limit=50) if m["user"] == self.b)
        self.assertTrue(any("mêmes moments" in r for r in peer["reasons"]))

    def test_password_change_and_logout_other_devices(self):
        self.client.force_login(self.a)
        other = self.client_class()
        other.force_login(self.a)
        page = self.client.get(reverse("courses:settings"))
        self.assertContains(page, "Déconnecter tous les autres appareils")
        self.client.post(reverse("courses:settings_logout_others"))
        self.assertEqual(other.get(reverse("courses:settings")).status_code, 302)  # déconnecté
        self.assertEqual(self.client.get(reverse("courses:settings")).status_code, 200)  # toujours connecté

        self.a.set_password("Ancien@2024x")
        self.a.save()
        self.client.force_login(self.a)
        self.client.post(
            reverse("courses:settings"),
            {"section": "password", "old_password": "Ancien@2024x",
             "new_password1": "Nouveau#Pass2026", "new_password2": "Nouveau#Pass2026"},
        )
        self.a.refresh_from_db()
        self.assertTrue(self.a.check_password("Nouveau#Pass2026"))

    def test_export_is_a_pdf_without_face_signature(self):
        self.a.profile.face_descriptor = [0.123456] * 128
        self.a.profile.face_enabled_at = timezone.now()
        self.a.profile.save()
        self.client.force_login(self.a)
        r = self.client.get(reverse("courses:settings_export"))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertIn(".pdf", r["Content-Disposition"])
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertNotIn(b"0.123456", r.content)


class AdvancedSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.student = User.objects.get(username="etudiant1")
        cls.teacher = User.objects.get(username="enseignant")
        cls.student.set_password("Etudiant@2024x")
        cls.student.save()

    def _login(self, ua="Mozilla/5.0 (Windows NT 10.0) Chrome/120", ip="127.0.0.1", **extra):
        return self.client.post(
            reverse("login"),
            {"username": "etudiant1", "password": "Etudiant@2024x", "account_type": "student", **extra},
            HTTP_USER_AGENT=ua, REMOTE_ADDR=ip,
        )

    # ─── Alerte de connexion ───
    def test_new_device_triggers_alert_email_and_block(self):
        from django.core import mail

        from .models import LoginAlert

        self._login()
        self.client.logout()
        self.assertEqual(LoginAlert.objects.count(), 0)  # 1re connexion : référence
        mail.outbox.clear()
        self._login(ua="Mozilla/5.0 (iPhone) Safari/604", ip="10.0.0.42")
        alert = LoginAlert.objects.get()
        self.assertTrue(any("Nouvel appareil" in r for r in alert.reasons))
        self.assertTrue(any("10.0.0.42" in r for r in alert.reasons))
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"https?://\S+/securite/alerte/\S+/", mail.outbox[0].body).group(0)
        path = link.split("://", 1)[1].split("/", 1)[1]
        r = self.client.post("/" + path, {"action": "block"})
        alert.refresh_from_db()
        self.assertEqual(alert.status, "blocked")
        self.student.refresh_from_db()
        self.assertFalse(self.student.has_usable_password())
        self.assertEqual(self.client.get(reverse("courses:settings")).status_code, 302)  # déconnecté

    def test_qr_login_removed(self):
        self.assertNotContains(self.client.get(reverse("login")), "QR code")
        self.assertEqual(self.client.get("/connexion/qr/").status_code, 404)

    # ─── Carte étudiant ───
    def test_student_card_verification(self):
        self.client.force_login(self.student)
        r = self.client.get(reverse("courses:student_card"))
        self.assertContains(r, "Ma carte étudiant")
        url = re.search(r"/carte/verifier/[^\"'\s<]+/", self.client.get(reverse("courses:student_card_qr")).json()["url"]).group(0)
        # L'étudiant qui scanne sa propre carte arrive sur son profil
        self.assertRedirects(self.client.get(url), reverse("courses:profile"), fetch_redirect_response=False)
        self.assertContains(self.client.get(url + "?verifier=1"), "Carte valide")
        self.assertEqual(self.client.get(reverse("card_scanner")).status_code, 200)
        # …mais un autre étudiant ne peut pas ouvrir cette carte
        other = get_user_model().objects.get(username="etudiant2")
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.teacher)
        # Carte valide : le profil de l'étudiant s'ouvre directement
        from .teacher_views import my_students

        r = self.client.get(url)
        if my_students(self.teacher).filter(pk=self.student.pk).exists():
            self.assertRedirects(r, reverse("courses:back_student_detail", args=[self.student.pk]), fetch_redirect_response=False)
            self.assertContains(self.client.get(r.url), "Carte étudiant vérifiée")
        else:   # pas un de ses étudiants : identité seulement
            self.assertContains(r, "Carte valide")
        self.assertContains(self.client.get(url + "?verifier=1"), "Carte valide")
        admin = get_user_model().objects.create_user("adm_card", "adm_card@esprit.tn", "x", is_superuser=True, is_staff=True)
        self.client.force_login(admin)
        self.assertRedirects(self.client.get(url), reverse("courses:admin_user_detail", args=[self.student.pk]), fetch_redirect_response=False)
        # L'admin ouvre la carte de l'étudiant depuis sa fiche
        self.assertContains(self.client.get(reverse("courses:admin_user_detail", args=[self.student.pk])), "Carte étudiant")
        r = self.client.get(reverse("courses:admin_student_card", args=[self.student.pk]))
        self.assertContains(r, "Scanner la carte")
        self.assertContains(r, self.student.username)
        self.assertIn("/carte/verifier/", self.client.get(reverse("courses:admin_student_card_qr", args=[self.student.pk])).json()["url"])
        self.assertEqual(self.client.get(reverse("courses:admin_student_card", args=[admin.pk])).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("courses:admin_student_card", args=[self.student.pk])).status_code, 403)
        self.client.force_login(admin)
        # Téléphone non connecté : scan -> connexion -> profil (même si le QR a expiré entre-temps)
        resume = reverse("card_scan_resume")
        for who, expected in ((self.student, reverse("courses:profile")),
                              (admin, reverse("courses:admin_user_detail", args=[self.student.pk]))):
            self.client.logout()
            r = self.client.get(url)
            self.assertRedirects(r, f"{reverse('login')}?next={resume}", fetch_redirect_response=False)
            self.client.force_login(who)
            self.assertRedirects(self.client.get(resume), expected, fetch_redirect_response=False)
            self.assertRedirects(self.client.get(resume), reverse("courses:role_home"), fetch_redirect_response=False)
        self.client.logout()
        r = self.client.get(url[:-6] + "xxxxx/")
        self.assertContains(r, "Carte non valide")
        self.assertNotContains(r, self.student.username)
        self.assertNotIn("card_scan", self.client.session)
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(url[:-6] + "xxxxx/"), "Carte non valide")
        self.student.is_active = False
        self.student.save()
        self.assertContains(self.client.get(url), "Compte désactivé")

    # ─── Mode absence ───
    def test_absence_mode_effects(self):
        from .models import StudyPair, UserPreferences

        peer = get_user_model().objects.get(username="etudiant2")
        self.client.force_login(peer)
        until = (timezone.localdate() + timedelta(days=10)).isoformat()
        self.client.post(reverse("courses:settings"), {"section": "absence", "absence_reason": "stage", "absence_until": until})
        prefs = UserPreferences.objects.get(user=peer)
        self.assertTrue(prefs.absence_active)
        self.assertContains(self.client.get(reverse("courses:student_dashboard")), "Mode absence activé")
        self.assertNotIn(peer, [m["user"] for m in intelligence.match_students(self.student, limit=50)])
        self.client.force_login(self.student)
        self.client.post(reverse("courses:pair_invite", args=[peer.pk]))
        self.assertFalse(StudyPair.objects.exists())
        # Retour
        self.client.force_login(peer)
        self.client.post(reverse("courses:settings"), {"section": "absence", "action": "end"})
        prefs.refresh_from_db()
        self.assertFalse(prefs.absence_active)

    # ─── Accessibilité ───
    def test_accessibility_preferences_applied(self):
        self.client.force_login(self.student)
        self.client.post(reverse("courses:settings"), {"section": "accessibility", "dyslexia_font": "on", "high_contrast": "on", "tts_enabled": "on"})
        r = self.client.get(reverse("courses:student_dashboard"))
        self.assertContains(r, 'data-dyslexia="1"')
        self.assertContains(r, 'data-contrast="high"')
        self.assertContains(r, "js/tts.js")


class TeacherSpaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.teacher = User.objects.get(username="enseignant")
        cls.other_teacher = User.objects.get(username="enseignant2")
        cls.admin = User.objects.get(username="admin")
        cls.student = User.objects.get(username="etudiant2")
        cls.foreign = User.objects.get(username="etudiant_gc")  # pas dans les modules de « enseignant »

    # ─── 1. Activation par invitation ───
    def test_admin_invites_teacher_who_sets_password(self):
        from django.core import mail

        self.client.force_login(self.admin)
        mail.outbox.clear()
        r = self.client.post(reverse("courses:admin_user_create"), {
            "first_name": "Nadia", "last_name": "Ben Ali", "email": "nadia.benali@esprit.tn",
            "role": "teacher", "send_invitation": "on", "is_active": "on",
        })
        user = get_user_model().objects.get(email="nadia.benali@esprit.tn")
        self.assertRedirects(r, reverse("courses:admin_user_detail", args=[user.pk]), fetch_redirect_response=False)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertContains(self.client.get(reverse("courses:admin_user_detail", args=[user.pk])), "Invitation en attente")
        link = re.search(r"https?://\S+/compte/activer/\S+/", mail.outbox[0].body).group(0)
        path = "/" + link.split("://", 1)[1].split("/", 1)[1]
        self.client.logout()
        self.assertContains(self.client.get(path), "Activer mon compte")
        r = self.client.post(path, {"new_password1": "Prof@UniSphere2026", "new_password2": "Prof@UniSphere2026"})
        self.assertRedirects(r, reverse("courses:profile_edit"), fetch_redirect_response=False)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Prof@UniSphere2026"))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        # Lien à usage unique
        self.client.logout()
        self.assertContains(self.client.get(path), "déjà activé", status_code=400)

    def test_admin_create_without_invitation_requires_password(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("courses:admin_user_create"), {
            "first_name": "A", "last_name": "B", "email": "ab@esprit.tn", "role": "teacher", "is_active": "on",
        })
        self.assertContains(r, "Saisissez un mot de passe")

    # ─── 2. Profil professionnel ───
    def test_teacher_professional_profile(self):
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("courses:profile_edit"))
        self.assertContains(r, "Profil professionnel")
        self.assertNotContains(r, 'name="skills"')
        self.client.post(reverse("courses:profile_edit"), {
            "first_name": "Sami", "last_name": "Prof", "email": self.teacher.email,
            "department": "info", "grade": "ma", "specialties": "IA, bases de données",
            "office": "Bloc E 204", "office_hours": "Mardi 14h–16h",
        })
        p = UserProfile.objects.get(user=self.teacher)
        self.assertEqual((p.department, p.grade, p.office), ("info", "ma", "Bloc E 204"))
        self.assertEqual(p.specialty_list, ["IA", "bases de données"])
        self.assertContains(self.client.get(reverse("courses:profile")), "Maître assistant")
        # L'étudiant garde ses champs à lui
        self.client.force_login(self.student)
        r = self.client.get(reverse("courses:profile_edit"))
        self.assertContains(r, 'name="skills"')
        self.assertNotContains(r, 'name="department"')

    # ─── 3. Mes étudiants ───
    def test_students_list_filters_and_pdf(self):
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("courses:back_students"))
        self.assertContains(r, "@etudiant2")
        self.assertNotContains(r, "@etudiant_gc")
        r = self.client.get(reverse("courses:back_students"), {"program": "3IA"})
        self.assertContains(r, "@etudiant3")
        self.assertNotContains(r, "@etudiant2<")
        r = self.client.get(reverse("courses:back_students"), {"q": "etu_3a"})
        self.assertEqual(len(r.context["rows"]), 1)
        r = self.client.get(reverse("courses:back_students"), {"format": "pdf"})
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_teacher_cannot_open_foreign_student(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("courses:back_student_detail", args=[self.foreign.pk])).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("courses:back_students")).status_code, 302)

    # ─── 4. Suivi personnalisé ───
    def test_followup_notes_status_and_encouragement(self):
        from .models import FollowUpNote, Notification, StudentFollowUp

        url = reverse("courses:back_student_detail", args=[self.student.pk])
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(url), "Notes privées")
        self.client.post(url, {"action": "note", "text": "Difficultés en SQL"})
        self.client.post(url, {"action": "message", "template": "relance", "text": "On se voit jeudi ?"})
        n = Notification.objects.filter(recipient=self.student).latest("created_at")
        self.assertIn("On se voit jeudi ?", n.message)
        follow = StudentFollowUp.objects.get(teacher=self.teacher, student=self.student)
        self.assertEqual(follow.status, "in_progress")  # passe automatiquement « En suivi »
        self.client.post(url, {"action": "status", "status": "resolved"})
        follow.refresh_from_db()
        self.assertEqual(follow.status, "resolved")
        self.assertEqual(FollowUpNote.objects.filter(teacher=self.teacher, student=self.student, kind="note").count(), 1)
        # Notes privées : un autre enseignant ne les voit pas, l'étudiant non plus
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse("courses:front_notifications")), "Difficultés en SQL")

    # ─── 7. Présence ───
    def test_attendance_by_card_and_manual(self):
        from .models import AttendanceRecord, AttendanceSession

        self.client.force_login(self.teacher)
        r = self.client.post(reverse("courses:back_attendance"), {"title": "Examen BD", "kind": "exam", "room": "A12"})
        session = AttendanceSession.objects.get()
        self.assertRedirects(r, reverse("courses:back_attendance_detail", args=[session.pk]), fetch_redirect_response=False)

        # L'étudiant affiche sa carte, l'enseignant la vérifie (scan téléphone) → ajouté à la feuille
        student_client = self.client_class()
        student_client.force_login(self.student)
        card_url = student_client.get(reverse("courses:student_card_qr")).json()["url"]
        path = "/" + card_url.split("://", 1)[1].split("/", 1)[1]
        # Carte valide : le profil de l'étudiant s'ouvre, avec le message de présence
        self.assertContains(self.client.get(path, follow=True), "Ajouté(e) à la feuille")
        self.assertContains(self.client.get(path, follow=True), "Déjà sur la feuille")
        # Collage du lien dans la page
        peer = get_user_model().objects.get(username="etudiant3")
        student_client.force_login(peer)
        card_url = student_client.get(reverse("courses:student_card_qr")).json()["url"]
        self.client.post(reverse("courses:back_attendance_detail", args=[session.pk]), {"action": "card", "token": card_url})
        # Ajout manuel (refusé pour un étudiant hors de mes modules)
        manual = get_user_model().objects.get(username="etu_3a")  # 3A : classe de « enseignant » dans le seed
        detail = reverse("courses:back_attendance_detail", args=[session.pk])
        self.client.post(detail, {"action": "add", "student": manual.pk})
        self.client.post(detail, {"action": "add", "student": self.foreign.pk})
        self.assertEqual(
            sorted(AttendanceRecord.objects.values_list("student__username", "method")),
            [("etu_3a", "manual"), ("etudiant2", "card"), ("etudiant3", "card")],
        )
        self.assertEqual(self.client.get(reverse("courses:back_attendance_state", args=[session.pk])).json()["count"], 3)
        # Faux lien refusé
        r = self.client.post(detail, {"action": "card", "token": "abc"}, follow=True)
        self.assertContains(r, "invalide")
        # PDF + clôture
        pdf = self.client.get(detail, {"format": "pdf"})
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.client.post(detail, {"action": "close"})
        session.refresh_from_db()
        self.assertFalse(session.is_open)
        # Séance clôturée : une carte vérifiée n'est plus ajoutée
        self.assertNotContains(self.client.get(path, follow=True), "feuille de présence")

    # ─── 8. Annonces ───
    def test_announcement_to_program(self):
        from .models import Announcement, Notification

        self.client.force_login(self.teacher)
        r = self.client.get(reverse("courses:back_announcements"))
        self.assertContains(r, "Tous mes étudiants (8)")  # 1A, 2A, 3A et 3IA dans le seed
        before = Notification.objects.count()
        self.client.post(reverse("courses:back_announcements"), {
            "audience": "program:3A", "title": "TP déplacé", "message": "Le TP passe à jeudi.", "level": "warning",
        })
        self.assertEqual(Notification.objects.count() - before, 1)
        n = Notification.objects.latest("created_at")
        self.assertEqual(n.recipient.username, "etu_3a")
        self.assertEqual(n.title, "📢 TP déplacé")
        self.assertEqual(Announcement.objects.get().recipients_count, 1)
        # Groupe inconnu → rien n'est envoyé
        self.client.post(reverse("courses:back_announcements"), {"audience": "program:1GC", "title": "x", "message": "y"})
        self.assertEqual(Announcement.objects.count(), 1)

    # ─── 9. Statistiques ───
    def test_stats_page(self):
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("courses:back_stats"))
        self.assertContains(r, "Statistiques de mes étudiants")
        self.assertEqual(r.context["kpi"]["total"], 8)
        self.assertContains(r, 'id="raw-filieres"')

    # ─── Paramètres adaptés à l'enseignant ───
    def test_teacher_settings_page(self):
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("courses:settings"))
        self.assertContains(r, "🎓 Enseignement")
        self.assertContains(r, "Profil professionnel complet")
        self.assertContains(r, "Mission / conférence")
        self.assertNotContains(r, "Binômes")
        self.assertNotContains(r, '<option value="stage">')
        # Côté étudiant, rien ne change
        self.client.force_login(self.student)
        r = self.client.get(reverse("courses:settings"))
        self.assertNotContains(r, "🎓 Enseignement")
        self.assertContains(r, '<option value="stage">')

    def test_teacher_preferences_apply(self):
        from .models import AttendanceSession, Notification

        self.client.force_login(self.teacher)
        UserProfile.objects.filter(user=self.teacher).update(office_hours="Mardi 14h–16h")
        self.client.post(reverse("courses:settings"), {
            "section": "teaching", "message_signature": "Bon courage !",
            "attendance_autoclose_hours": "2", "announcement_default_level": "deadline",
        })  # case « permanences » décochée
        url = reverse("courses:back_student_detail", args=[self.student.pk])
        self.client.post(url, {"action": "message", "template": "bravo"})
        n = Notification.objects.filter(recipient=self.student).latest("created_at")
        self.assertIn("Bon courage !", n.message)
        self.assertNotIn("Permanences", n.message)
        self.assertContains(self.client.get(reverse("courses:back_announcements")), 'value="deadline" checked')
        # Clôture automatique après 2 h
        s = AttendanceSession.objects.create(teacher=self.teacher, title="TP")
        AttendanceSession.objects.filter(pk=s.pk).update(created_at=timezone.now() - timedelta(hours=3))
        s.refresh_from_db()
        self.assertFalse(s.is_open)
        self.assertIsNone(AttendanceSession.open_for(self.teacher))
        # Absence enseignant : motif enseignant accepté, séance ouverte clôturée
        AttendanceSession.objects.create(teacher=self.teacher, title="Cours")
        until = (timezone.localdate() + timedelta(days=5)).isoformat()
        self.client.post(reverse("courses:settings"), {"section": "absence", "absence_reason": "mission", "absence_until": until})
        from .models import UserPreferences

        self.assertTrue(UserPreferences.objects.get(user=self.teacher).absence_active)
        self.assertFalse(AttendanceSession.objects.filter(teacher=self.teacher, closed_at__isnull=True).exists())
        # Motif étudiant refusé pour un enseignant
        self.client.post(reverse("courses:settings"), {"section": "absence", "action": "end"})
        self.client.post(reverse("courses:settings"), {"section": "absence", "absence_reason": "stage", "absence_until": until})
        self.assertFalse(UserPreferences.objects.get(user=self.teacher).absence_active)

    def test_support_page_has_no_contact_button_for_teacher(self):
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("courses:back_support"))
        self.assertNotContains(r, "📩 Contacter")
        self.assertContains(r, "Ouvrir la fiche de suivi")


class AdminCenterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.admin = User.objects.get(username="admin")
        cls.teacher = User.objects.get(username="enseignant")
        cls.student = User.objects.get(username="etudiant2")
        cls.foreign = User.objects.get(username="etudiant_gc")

    def setUp(self):
        self.client.force_login(self.admin)

    # ─── Paramètres adaptés à l'admin ───
    def test_admin_settings_page_is_admin_specific(self):
        from .models import UserPreferences

        r = self.client.get(reverse("courses:settings"))
        self.assertContains(r, 'id="admin"')
        self.assertNotContains(r, 'id="absence"')
        self.assertNotContains(r, 'id="privacy"')
        self.assertNotContains(r, 'id="teaching"')
        self.assertNotContains(r, "Supprimer mon compte")
        self.client.post(reverse("courses:settings"), {
            "section": "admin", "admin_users_per_page": "50",
        })
        prefs = UserPreferences.for_user(self.admin)
        self.assertEqual(prefs.admin_users_per_page, 50)
        self.assertFalse(prefs.admin_invite_by_default)
        self.assertFalse(prefs.admin_notify_lockouts)
        self.assertEqual(self.client.get(reverse("courses:admin_users")).context["page"].paginator.per_page, 50)
        form = self.client.get(reverse("courses:admin_user_create")).context["form"]
        self.assertFalse(form.initial.get("send_invitation"))
        # le mode absence est refusé pour un admin
        self.client.post(reverse("courses:settings"), {
            "section": "absence", "absence_reason": "conge", "absence_until": "2099-01-01",
        })
        self.assertFalse(UserPreferences.for_user(self.admin).absence_active)

    def test_lockout_notification_respects_admin_preference(self):
        from .admin_tools import LOCK_MAX_FAILURES, register_failure
        from .models import Notification, UserPreferences

        prefs = UserPreferences.for_user(self.admin)
        prefs.admin_notify_lockouts = False
        prefs.save()
        for _ in range(LOCK_MAX_FAILURES):
            register_failure(self.student, "10.0.0.9")
        self.assertFalse(Notification.objects.filter(recipient=self.admin, title__contains="verrouillé").exists())
        prefs.admin_notify_lockouts = True
        prefs.save()
        for _ in range(LOCK_MAX_FAILURES):
            register_failure(self.foreign, "10.0.0.9")
        self.assertTrue(Notification.objects.filter(recipient=self.admin, title__contains="verrouillé").exists())

    def test_3d_views_receive_their_data(self):
        """Chaque vue 3D reçoit ses données (json_script) et garde un contenu de repli."""
        import json

        r = self.client.get(reverse("courses:admin_security"))
        self.assertContains(r, 'data-u3d="globe"')
        globe = r.context["globe"]
        self.assertIn("campus", globe)
        for p in globe["points"]:
            self.assertIn(p["tone"], ("success", "warn", "danger"))
        r = self.client.get(reverse("courses:admin_groups"))
        self.assertContains(r, 'id="org-data"')
        org = json.loads(json.dumps(r.context["org"]))  # sérialisable
        self.assertTrue(org["admins"])
        r = self.client.get(reverse("courses:admin_dashboard"))
        self.assertContains(r, 'data-u3d="roles"')
        self.assertContains(r, 'data-u3d="logins"')
        self.assertContains(self.client.get(reverse("courses:settings")), 'data-u3d="shield"')
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("courses:back_students"))
        self.assertContains(r, 'id="cloud-data"')
        self.assertEqual(len(r.context["cloud"]), len(r.context["rows"]))
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse("courses:profile")), 'data-u3d="avatar"')
        self.assertContains(self.client.get(reverse("courses:student_card")), 'id="sc-flip-btn"')
        self.client.logout()  # la page de connexion redirige un utilisateur déjà connecté
        self.assertContains(self.client.get(reverse("login")), 'data-u3d="login"')

    def test_removed_admin_pages(self):
        from django.urls import NoReverseMatch

        for name in ("admin_activity", "admin_support"):
            with self.assertRaises(NoReverseMatch):
                reverse(f"courses:{name}")
        self.assertEqual(self.client.get("/console/activite/").status_code, 404)
        self.assertEqual(self.client.get("/console/accompagnement/").status_code, 404)

    # ─── 1. Import en masse ───
    def test_import_csv_preview_then_create_with_invitations(self):
        from django.core import mail
        from django.core.files.uploadedfile import SimpleUploadedFile

        from .models import AuditLog

        csv_data = (
            "Prénom;Nom;E-mail;Rôle;Parcours;Matricule\n"
            "Amel;Haddad;amel.haddad@esprit.tn;etudiant;3IA;241JFT9001\n"
            "Omar;Sassi;omar.sassi@gmail.com;etudiant;1A;\n"          # email non ESPRIT → erreur
            "Lina;Ayari;lina.ayari@esprit.tn;enseignant;;\n"
            "Doublon;X;amel.haddad@esprit.tn;etudiant;3IA;\n"          # doublon dans le fichier
        ).encode("utf-8")
        r = self.client.post(reverse("courses:admin_users_import"), {
            "file": SimpleUploadedFile("liste.csv", csv_data, content_type="text/csv"), "default_role": "student",
        })
        self.assertEqual(r.context["preview"]["ok"], 2)
        self.assertEqual(r.context["preview"]["ko"], 2)
        self.assertContains(r, "Email en double")
        self.assertFalse(get_user_model().objects.filter(email="amel.haddad@esprit.tn").exists())  # rien avant confirmation
        mail.outbox.clear()
        self.client.post(reverse("courses:admin_users_import"), {"step": "confirm", "send_invitations": "on"})
        amel = get_user_model().objects.get(email="amel.haddad@esprit.tn")
        self.assertEqual(amel.profile.academic_level, "3IA")
        self.assertFalse(amel.has_usable_password())
        self.assertEqual(get_user_model().objects.get(email="lina.ayari@esprit.tn").profile.role, "teacher")
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(AuditLog.objects.filter(action="import").exists())

    def test_import_xlsx_and_template(self):
        import openpyxl
        from django.core.files.uploadedfile import SimpleUploadedFile

        tpl = self.client.get(reverse("courses:admin_users_import_template"))
        self.assertEqual(tpl.status_code, 200)
        wb = openpyxl.Workbook()
        wb.active.append(["prenom", "nom", "email", "parcours"])
        wb.active.append(["Rim", "Jaziri", "rim.jaziri@esprit.tn", "Intelligence Artificielle"])
        buf = io.BytesIO()
        wb.save(buf)
        r = self.client.post(reverse("courses:admin_users_import"), {
            "file": SimpleUploadedFile("l.xlsx", buf.getvalue()), "default_role": "student",
        })
        self.assertEqual(r.context["preview"]["ok"], 1, r.context["preview"]["rows"])

    # ─── 2 & 3. Actions groupées + export ───
    def test_bulk_actions_and_self_protection(self):
        User = get_user_model()
        ids = [self.student.pk, self.foreign.pk, self.admin.pk]
        self.client.post(reverse("courses:admin_users_bulk"), {"ids": ids, "action": "deactivate"})
        self.assertFalse(User.objects.get(pk=self.student.pk).is_active)
        self.assertTrue(User.objects.get(pk=self.admin.pk).is_active)  # jamais soi-même
        self.client.post(reverse("courses:admin_users_bulk"), {"ids": [self.student.pk], "action": "program", "program": "3IA"})
        self.assertEqual(UserProfile.objects.get(user=self.student).academic_level, "3IA")
        self.client.post(reverse("courses:admin_users_bulk"), {"ids": [self.foreign.pk], "action": "delete", "confirm": "non"})
        self.assertTrue(User.objects.filter(pk=self.foreign.pk).exists())
        self.client.post(reverse("courses:admin_users_bulk"), {"ids": [self.foreign.pk], "action": "delete", "confirm": "SUPPRIMER"})
        self.assertFalse(User.objects.filter(pk=self.foreign.pk).exists())

    def test_export_xlsx_and_pdf_follow_filters(self):
        import openpyxl

        r = self.client.get(reverse("courses:admin_users"), {"role": "teacher", "format": "xlsx"})
        ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
        roles = {row[4] for row in ws.iter_rows(min_row=2, values_only=True)}
        self.assertEqual(roles, {"Enseignant"})
        pdf = self.client.get(reverse("courses:admin_users"), {"format": "pdf"})
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    # ─── 4. Journal d'audit ───
    def test_audit_records_diff_on_edit(self):
        from .models import AuditLog

        self.client.post(reverse("courses:admin_user_edit", args=[self.student.pk]), {
            "first_name": "Youssef", "last_name": "Gharbi", "email": self.student.email, "role": "teacher",
            "is_active": "on",
        })
        log = AuditLog.objects.filter(target=self.student).latest("created_at")
        self.assertEqual(log.action, "role_change")
        self.assertEqual(log.changes["Rôle"], ["Étudiant", "Enseignant"])
        self.assertEqual(log.actor, self.admin)
        r = self.client.get(reverse("courses:admin_audit"), {"action": "role_change"})
        self.assertContains(r, "Étudiant")

    # ─── 5. Verrouillage + centre de sécurité ───
    def test_lockout_after_failures_and_unlock(self):
        from .models import AccountLock

        self.student.set_password("Bon@Mot2passe")
        self.student.save()
        c = self.client_class()
        for _ in range(5):
            c.post(reverse("login"), {"username": "etudiant2", "password": "faux", "account_type": "student"})
        r = c.post(reverse("login"), {"username": "etudiant2", "password": "Bon@Mot2passe", "account_type": "student"})
        self.assertContains(r, "temporairement verrouillé")
        self.assertNotIn("_auth_user_id", c.session)
        r = self.client.get(reverse("courses:admin_security"))
        self.assertContains(r, "Déverrouiller")
        self.client.post(reverse("courses:admin_security"), {"action": "unlock", "lock": AccountLock.objects.get().pk})
        c.post(reverse("login"), {"username": "etudiant2", "password": "Bon@Mot2passe", "account_type": "student"})
        self.assertEqual(c.session["_auth_user_id"], str(self.student.pk))

    # ─── 6. Se connecter en tant que ───
    def test_impersonation_flow(self):
        from .models import AuditLog, LoginHistory

        before = LoginHistory.objects.count()
        r = self.client.post(reverse("courses:impersonate_start", args=[self.student.pk]))
        self.assertEqual(self.client.session["_auth_user_id"], str(self.student.pk))
        self.assertEqual(LoginHistory.objects.count(), before)  # pas de fausse connexion
        r = self.client.get(reverse("courses:student_dashboard"))
        self.assertContains(r, "en tant que")
        # Secrets protégés
        r = self.client.get(reverse("courses:settings_export"))
        self.assertEqual(r.status_code, 302)
        # Pas d'accès à la console pendant l'incarnation
        self.assertNotEqual(self.client.get(reverse("courses:admin_users")).status_code, 200)
        self.client.post(reverse("courses:impersonate_stop"))
        self.assertEqual(self.client.session["_auth_user_id"], str(self.admin.pk))
        self.assertEqual(AuditLog.objects.filter(action__in=["imp_start", "imp_stop"]).count(), 2)
        # Interdit sur un autre admin
        other = get_user_model().objects.create_user("admin2", "a2@esprit.tn", "x", is_superuser=True)
        self.client.post(reverse("courses:impersonate_start", args=[other.pk]))
        self.assertEqual(self.client.session["_auth_user_id"], str(self.admin.pk))

    # ─── 9. Groupes ───
    def test_groups_split_and_teacher_access(self):
        from .models import StudentGroup
        from .teacher_views import my_students

        year = StudentGroup.current_year()
        r = self.client.post(reverse("courses:admin_groups"), {"action": "create", "name": "1GC-A", "program": "1GC", "academic_year": year})
        g = StudentGroup.objects.get(name="1GC-A")
        self.assertRedirects(r, reverse("courses:admin_group_detail", args=[g.pk]), fetch_redirect_response=False)
        self.client.post(reverse("courses:admin_group_detail", args=[g.pk]), {"action": "add_students", "students": [self.foreign.pk]})
        self.assertNotIn(self.foreign, my_students(self.teacher))
        self.client.post(reverse("courses:admin_group_detail", args=[g.pk]), {"action": "teachers", "teachers": [self.teacher.pk]})
        self.assertIn(self.foreign, my_students(self.teacher))  # rattaché via le groupe
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("courses:back_students")), "1GC-A")
        # Répartition automatique
        self.client.force_login(self.admin)
        for i in range(4):
            u = get_user_model().objects.create_user(f"s3ia{i}", f"s3ia{i}@esprit.tn", "x", last_name=f"Z{i}")
            UserProfile.objects.filter(user=u).update(role="student", academic_level="3IA")
        self.client.post(reverse("courses:admin_groups"), {"action": "split", "program": "3IA", "count": "2", "academic_year": year})
        sizes = sorted(g.students.count() for g in StudentGroup.objects.filter(program="3IA"))
        self.assertEqual(sum(sizes), get_user_model().objects.filter(profile__academic_level="3IA", is_active=True, profile__role="student").count())
        self.assertLessEqual(sizes[-1] - sizes[0], 1)  # équilibré

    # ─── 10. Absences ───
    def test_absences_overview_and_end(self):
        from .models import UserPreferences

        prefs = UserPreferences.for_user(self.teacher)
        prefs.absence_reason, prefs.absence_until = "mission", timezone.localdate() + timedelta(days=3)
        prefs.save()
        r = self.client.get(reverse("courses:admin_absences"))
        self.assertContains(r, "Mission / conférence")
        self.client.post(reverse("courses:admin_absences"), {"action": "end", "prefs": prefs.pk})
        prefs.refresh_from_db()
        self.assertFalse(prefs.absence_active)

    # ─── 11. Suivi des enseignants ───
    def test_teachers_overview_and_reminder(self):
        from .models import Notification

        r = self.client.get(reverse("courses:admin_teachers"))
        self.assertContains(r, "Profils incomplets")
        self.client.post(reverse("courses:admin_teachers"), {"action": "remind", "user": self.teacher.pk})
        self.assertTrue(Notification.objects.filter(recipient=self.teacher, title__contains="profil professionnel").exists())

    # ─── 12. Données personnelles ───
    def test_users_cannot_request_account_deletion(self):
        from django.urls import NoReverseMatch

        with self.assertRaises(NoReverseMatch):
            reverse("courses:account_deletion_request")
        for user in (self.student, self.teacher):
            self.client.force_login(user)
            r = self.client.get(reverse("courses:settings"))
            self.assertNotContains(r, "Supprimer mon compte")
            self.assertEqual(self.client.post("/parametres/suppression-compte/").status_code, 404)

    def test_anonymize_inactive_requires_confirmation(self):
        old = get_user_model().objects.create_user("vieux", "vieux@esprit.tn", "x")
        get_user_model().objects.filter(pk=old.pk).update(date_joined=timezone.now() - timedelta(days=800))
        r = self.client.get(reverse("courses:admin_privacy"), {"months": 12})
        self.assertContains(r, "@vieux")
        self.client.post(reverse("courses:admin_privacy") + "?months=12", {"action": "anonymize", "ids": [old.pk], "confirm": "oui"})
        old.refresh_from_db()
        self.assertEqual(old.username, "vieux")
        self.client.post(reverse("courses:admin_privacy") + "?months=12", {"action": "anonymize", "ids": [old.pk], "confirm": "ANONYMISER"})
        old.refresh_from_db()
        self.assertTrue(old.username.startswith("anonyme-"))


class StaffRecommendationsTests(TestCase):
    """Recommandations par étudiant : périmètre des classes, signaux réels, lecture seule."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        from .models import TeacherProgramAssignment

        User = get_user_model()
        cls.teacher = User.objects.get(username="enseignant")
        cls.admin = User.objects.get(username="admin")
        cls.teacher_levels = set(
            TeacherProgramAssignment.objects.filter(teacher=cls.teacher).values_list("program_code", flat=True)
        )
        # Un quiz publié d'un module d'une classe de l'enseignant, et un étudiant inscrit à ce module.
        cls.quiz = (
            Quiz.objects.filter(is_published=True, is_practice=False, course__level__in=cls.teacher_levels,
                                course__enrollments__student__profile__role=UserProfile.Role.STUDENT)
            .select_related("course").first()
        )
        cls.level = cls.quiz.course.level
        cls.student = User.objects.filter(
            enrollments__course=cls.quiz.course, profile__academic_level=cls.level, is_active=True
        ).first()

    def url(self, **params):
        from urllib.parse import urlencode

        return reverse("courses:back_recommendations") + ("?" + urlencode(params) if params else "")

    def test_teacher_sees_only_assigned_classes(self):
        self.client.force_login(self.teacher)
        r = self.client.get(self.url(classe=self.level))
        self.assertEqual(r.status_code, 200)
        self.assertEqual({code for code, _ in r.context["classes"]}, self.teacher_levels)
        other = next(code for code in ("5GC", "4EM-AIR", "5A-FINTECH") if code not in self.teacher_levels)
        self.assertEqual(self.client.get(self.url(classe=other)).status_code, 404)

    def test_failed_quiz_puts_student_in_alert_with_reason(self):
        QuizAttempt.objects.create(student=self.student, quiz=self.quiz, score=20, passed=False)
        self.client.force_login(self.teacher)
        r = self.client.get(self.url(classe=self.level, filtre="alert"))
        rows = {row["user"].pk: row for row in r.context["rows"]}
        self.assertIn(self.student.pk, rows)
        self.assertTrue(any(rec["kind"] == "retry" for rec in rows[self.student.pk]["recommendations"]))
        self.assertContains(r, "Meilleur score 20 %")

    def test_page_is_read_only(self):
        from .models import Certificate, Enrollment, Notification

        before = (Certificate.objects.count(), Enrollment.objects.count(), Notification.objects.count())
        self.client.force_login(self.admin)
        r = self.client.get(reverse("courses:admin_recommendations") + f"?classe={self.level}")
        self.assertEqual(r.status_code, 200)
        self.assertTemplateUsed(r, "layouts/admin.html")
        self.assertEqual(before, (Certificate.objects.count(), Enrollment.objects.count(), Notification.objects.count()))

    def test_students_cannot_open_it(self):
        self.client.force_login(self.student)
        r = self.client.get(self.url())
        self.assertEqual(r.status_code, 302)


class PairAdvancedFeaturesTests(TestCase):
    """Tâches (priorité, retard, rappel, répartition) et minuteur synchronisé."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.a = User.objects.get(username="etudiant1")
        cls.b = User.objects.get(username="etudiant2")
        cls.c = User.objects.get(username="etudiant3")
        # Les binômes se forment entre étudiants de la même classe : on aligne b et c sur a.
        for u in (cls.b, cls.c):
            u.profile.academic_level = cls.a.profile.academic_level
            u.profile.save()

    _invite = StudyPairSpaceTests._invite
    _accept = StudyPairSpaceTests._accept

    def _active_pair(self):
        return self._accept(self._invite())

    def _task(self, pair, title, **kw):
        from .models import PairTask

        return PairTask.objects.create(pair=pair, title=title, created_by=self.a, **kw)

    def test_task_priority_and_overdue_display(self):
        from .models import PairTask

        pair = self._active_pair()
        self.client.force_login(self.a)
        self.client.post(
            reverse("courses:pair_task_add", args=[pair.pk]),
            {"title": "Rendre le TP", "priority": "1"},
        )
        self.assertEqual(PairTask.objects.get(title="Rendre le TP").priority, PairTask.Priority.HIGH)
        self._task(pair, "Projet en retard", due_date=timezone.localdate() - timedelta(days=3))
        r = self.client.get(reverse("courses:pair_space", args=[pair.pk]))
        self.assertContains(r, "En retard de 3 j")
        self.assertContains(r, "1 en retard")
        self.assertContains(r, 'class="ps-prio p1"')

    def test_reminder_sent_once_the_day_before(self):
        from .pair_logic import send_due_reminders

        pair = self._active_pair()
        tomorrow = timezone.localdate() + timedelta(days=1)
        self._task(pair, "Fiche chapitre 2", due_date=tomorrow)                      # les deux
        self._task(pair, "Exercices", due_date=tomorrow, assigned_to=self.b)          # b seul
        self._task(pair, "Plus tard", due_date=tomorrow + timedelta(days=5))          # trop loin
        before = Notification.objects.filter(title__startswith="⏰").count()
        self.assertEqual(send_due_reminders(), 3)   # 2 (les deux) + 1 (b)
        self.assertEqual(send_due_reminders(), 0)   # jamais deux fois
        self.assertEqual(Notification.objects.filter(title__startswith="⏰").count(), before + 3)
        self.assertTrue(Notification.objects.filter(recipient=self.b, title__contains="demain").exists())

    def test_auto_split_balances_weighted_load(self):
        from .models import PairTask

        pair = self._active_pair()
        self._task(pair, "Déjà à A", assigned_to=self.a, priority=PairTask.Priority.HIGH)  # A : 3
        for i, prio in enumerate([1, 2, 2, 3]):
            self._task(pair, f"Commune {i}", priority=prio)
        self.client.force_login(self.b)
        r = self.client.post(reverse("courses:pair_task_split", args=[pair.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(pair.tasks.filter(done=False, assigned_to__isnull=True).exists())
        load = {
            u.pk: sum(t.weight for t in pair.tasks.filter(assigned_to=u)) for u in (self.a, self.b)
        }
        # Total 11 : la répartition gloutonne donne 5 / 6 (écart ≤ poids max)
        self.assertLessEqual(abs(load[self.a.pk] - load[self.b.pk]), 3)

    def test_shared_timer_is_seen_by_both_members(self):
        pair = self._active_pair()
        url = reverse("courses:pair_timer", args=[pair.pk])
        self.client.force_login(self.a)
        self.client.post(url, {"action": "mode", "minutes": "50"})
        data = self.client.post(url, {"action": "start"}).json()["timer"]
        self.assertEqual(data["status"], "running")
        self.assertEqual(data["minutes"], 50)
        # B voit le même minuteur via le rafraîchissement de l'espace
        self.client.force_login(self.b)
        seen = self.client.get(reverse("courses:pair_chat", args=[pair.pk])).json()["timer"]
        self.assertEqual(seen["status"], "running")
        self.assertEqual(seen["by_id"], self.a.pk)
        self.assertGreater(seen["left"], 49 * 60)
        # B met en pause : A le voit
        self.client.post(url, {"action": "pause"})
        self.client.force_login(self.a)
        seen = self.client.get(reverse("courses:pair_chat", args=[pair.pk])).json()["timer"]
        self.assertEqual(seen["status"], "paused")
        self.client.post(url, {"action": "reset"})
        pair.refresh_from_db()
        self.assertIsNone(pair.timer_ends_at)

    def test_timer_reserved_to_members_of_active_pair(self):
        pair = self._invite()                      # en attente : pas encore actif
        url = reverse("courses:pair_timer", args=[pair.pk])
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(url, {"action": "start"}).status_code, 400)
        self.client.force_login(self.c)
        self.assertEqual(self.client.post(url, {"action": "start"}).status_code, 404)


class ClassesAndMatchingTests(TestCase):
    """Classes 3IA1…3IAn (répartition admin + affectation automatique) et matching par parcours."""

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user("adm", "adm@esprit.tn", "x", is_superuser=True, is_staff=True)
        UserProfile.objects.filter(user=self.admin).update(role="admin")
        self.students = []
        for i in range(13):
            u = User.objects.create_user(f"ia{i:02d}", f"ia{i}@esprit.tn", "x", first_name=f"Prenom{i}", last_name=f"Nom{i:02d}")
            p = u.profile
            p.role, p.academic_level = "student", "3IA"
            p.save()
            self.students.append(u)
        self.other = User.objects.create_user("gc1", "gc1@esprit.tn", "x", first_name="Gael", last_name="Civil")
        p = self.other.profile
        p.role, p.academic_level = "student", "1GC"
        p.save()

    def _split(self, **extra):
        from .models import StudentGroup

        data = {"action": "split", "program": "3IA", "count": "6", "academic_year": StudentGroup.current_year()}
        data.update(extra)
        self.client.force_login(self.admin)
        return self.client.post(reverse("courses:admin_groups"), data)

    def test_admin_creates_3ia1_to_3ia6_balanced(self):
        from .classes import program_classes

        self._split()
        classes = program_classes("3IA")
        self.assertEqual([g.name for g in classes], [f"3IA{i}" for i in range(1, 7)])
        sizes = [g.students.count() for g in classes]
        self.assertEqual(sum(sizes), 13)
        self.assertLessEqual(max(sizes) - min(sizes), 1)
        # Relancer ne crée pas de nouvelles classes et ne déplace personne
        self._split()
        self.assertEqual(len(program_classes("3IA")), 6)
        self.assertEqual(sum(g.students.count() for g in program_classes("3IA")), 13)

    def test_new_student_is_auto_assigned_to_smallest_class(self):
        from .classes import current_class, program_classes

        self._split()
        smallest = min(program_classes("3IA"), key=lambda g: (g.students.count(), g.name))
        u = get_user_model().objects.create_user("newbie", "newbie@esprit.tn", "x")
        p = u.profile
        p.role, p.academic_level = "student", "3IA"
        p.save()
        self.assertEqual(current_class(u), smallest)
        # Changement de parcours : quitte la classe 3IA
        p.academic_level = "1GC"
        p.save()
        self.assertIsNone(current_class(u))

    def test_matching_only_same_program_with_class_search_and_sort(self):
        self._split()
        me = self.students[0]
        self.client.force_login(me)
        url = reverse("courses:student_matching")
        r = self.client.get(url)
        users = [m["user"] for m in r.context["matches"]]
        self.assertNotIn(self.other, users)                 # autre parcours exclu
        self.assertEqual(len(users), 12)
        self.assertContains(r, "🏫 3IA")
        # Recherche par nom
        r = self.client.get(url, {"q": "nom05"})
        self.assertEqual([m["user"].username for m in r.context["matches"]], ["ia05"])
        # Filtre par classe
        mine = r.context["my_class"].name
        r = self.client.get(url, {"classe": mine})
        self.assertTrue(all(m["group"] == mine for m in r.context["matches"]))
        # Tri par nom
        r = self.client.get(url, {"tri": "nom"})
        names = [m["user"].last_name for m in r.context["matches"]]
        self.assertEqual(names, sorted(names))
        # « Ma classe d'abord »
        r = self.client.get(url, {"tri": "ma_classe"})
        flags = [m["same_class"] for m in r.context["matches"]]
        self.assertEqual(flags, sorted(flags, reverse=True))

    def test_legacy_whole_program_group_is_merged_into_classes(self):
        from .classes import program_classes
        from .models import StudentGroup

        teacher = get_user_model().objects.create_user("prof", "prof@esprit.tn", "x")
        UserProfile.objects.filter(user=teacher).update(role="teacher")
        legacy = StudentGroup.objects.create(name="3IA", program="3IA", academic_year=StudentGroup.current_year())
        legacy.students.add(*self.students[:4])
        legacy.teachers.add(teacher)
        self._split()
        self.assertFalse(StudentGroup.objects.filter(name="3IA").exists())
        classes = program_classes("3IA")
        self.assertEqual([g.name for g in classes], [f"3IA{i}" for i in range(1, 7)])
        self.assertEqual(sum(g.students.count() for g in classes), 13)
        self.assertTrue(all(teacher in g.teachers.all() for g in classes))


class TeacherAITests(TestCase):
    """IA de l'espace enseignant : analyse étudiant, annonces, synthèse de classe."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.teacher = User.objects.get(username="enseignant")
        cls.student = User.objects.get(username="etudiant2")
        cls.foreign = User.objects.get(username="etudiant_gc")

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.client.force_login(self.teacher)

    def test_pages_show_ai_blocks(self):
        self.assertContains(self.client.get(reverse("courses:back_student_detail", args=[self.student.pk])), "Analyse IA")
        self.assertContains(self.client.get(reverse("courses:back_announcements")), "Rédiger avec l’IA")
        self.assertContains(self.client.get(reverse("courses:back_stats")), "Synthèse IA")

    def test_fallback_without_api_key(self):
        from unittest import mock

        with mock.patch("courses.llm.llm_configured", return_value=False):
            d = self.client.post(reverse("courses:back_ai_student", args=[self.student.pk])).json()
            self.assertEqual(d["source"], "auto")
            self.assertTrue(d["summary"] and d["actions"])
            self.assertIn(self.student.first_name or self.student.username, d["message"])
            a = self.client.post(reverse("courses:back_ai_announcement"), {"idea": "TP3 reporté à jeudi"}).json()
            self.assertEqual(a["source"], "auto")
            self.assertIn("TP3 reporté à jeudi", a["message"])
            c = self.client.post(reverse("courses:back_ai_stats")).json()
            self.assertEqual(c["source"], "auto")
            self.assertTrue(c["recommendations"])

    def test_llm_answer_used_and_no_personal_data_sent(self):
        from unittest import mock

        prompts = []

        def fake(system, prompt, **kw):
            prompts.append(prompt)
            return {"summary": "Résumé IA", "explanation": "Parce que…", "actions": ["Appeler"],
                    "message": "Bonjour {prenom}, courage !", "title": "Titre IA", "highlights": ["x"],
                    "recommendations": ["y"]}

        with mock.patch("courses.llm.llm_configured", return_value=True), mock.patch("courses.llm.chat_json", side_effect=fake):
            d = self.client.post(reverse("courses:back_ai_student", args=[self.student.pk])).json()
            self.client.post(reverse("courses:back_ai_stats"))
        self.assertEqual(d["source"], "ia")
        self.assertEqual(d["message"], f"Bonjour {self.student.first_name or self.student.username}, courage !")
        sent = "\n".join(prompts)
        for private in (self.student.username, self.student.email, self.student.last_name):
            if private:
                self.assertNotIn(private, sent)

    def test_access_rules(self):
        self.assertEqual(self.client.get(reverse("courses:back_ai_stats")).status_code, 405)
        self.assertEqual(self.client.post(reverse("courses:back_ai_student", args=[self.foreign.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("courses:back_ai_announcement"), {"idea": "x"}).status_code, 400)
        self.client.force_login(self.student)
        r = self.client.post(reverse("courses:back_ai_stats"))
        self.assertNotEqual(r.status_code, 200)


class StudentAdminAITests(TestCase):
    """IA des espaces étudiant (binômes) et admin (recherche, sécurité)."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        User = get_user_model()
        cls.admin = User.objects.get(username="admin")
        cls.student = User.objects.get(username="etudiant2")

    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    def _match(self):
        m = intelligence.match_students(self.student, limit=None, same_program=True)
        if not m:
            self.skipTest("aucun camarade compatible dans les données de démo")
        return m[0]["user"]

    def _pair(self):
        from .models import StudyPair

        peer = get_user_model().objects.filter(profile__role="student").exclude(pk=self.student.pk).first()
        return StudyPair.objects.create(inviter=self.student, invitee=peer, status=StudyPair.Status.ACCEPTED)

    def test_student_invite_and_plan_fallback(self):
        from unittest import mock

        from .models import PairTask

        self.client.force_login(self.student)
        peer = self._match()
        pair = self._pair()
        self.assertContains(self.client.get(reverse("courses:student_matching")), "Message IA")
        self.assertContains(self.client.get(reverse("courses:pair_space", args=[pair.pk])), "Planifier avec l’IA")
        with mock.patch("courses.llm.llm_configured", return_value=False):
            d = self.client.post(reverse("courses:pair_ai_invite", args=[peer.pk])).json()
            self.assertEqual(d["source"], "auto")
            self.assertTrue(d["message"].startswith(f"Salut {peer.first_name or peer.username}"))
            plan = self.client.post(reverse("courses:pair_ai_plan", args=[pair.pk]), {"objective": "Préparer l'examen de BD"}).json()
        self.assertGreaterEqual(len(plan["tasks"]), 4)
        r = self.client.post(reverse("courses:pair_ai_plan", args=[pair.pk]),
                             {"action": "add", "tasks": json.dumps(plan["tasks"][:3])}).json()
        self.assertEqual(r["added"], 3)
        self.assertEqual(PairTask.objects.filter(pair=pair).count(), 3)

    def test_student_ai_answer_without_personal_data(self):
        from unittest import mock

        self.client.force_login(self.student)
        peer = self._match()
        prompts = []

        def fake(system, prompt, **kw):
            prompts.append(prompt)
            return {"message": "Salut {prenom} ! On révise ensemble ?", "why": "Profils complémentaires."}

        with mock.patch("courses.llm.llm_configured", return_value=True), mock.patch("courses.llm.chat_json", side_effect=fake):
            d = self.client.post(reverse("courses:pair_ai_invite", args=[peer.pk])).json()
        self.assertEqual(d["source"], "ia")
        self.assertIn(peer.first_name or peer.username, d["message"])
        sent = "\n".join(prompts)
        for private in (self.student.username, self.student.email, peer.username, peer.email, peer.last_name):
            if private:
                self.assertNotIn(private, sent)

    def test_admin_search_and_security(self):
        from unittest import mock

        from .models import StudentGroup

        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("courses:admin_users")), "Recherche intelligente")
        self.assertContains(self.client.get(reverse("courses:admin_security")), "Analyse IA de la sécurité")
        g = StudentGroup.objects.filter(academic_year=StudentGroup.current_year()).first()
        query = "étudiants jamais connectés" + (f" de {g.name}" if g else "")
        with mock.patch("courses.llm.llm_configured", return_value=False):
            d = self.client.post(reverse("courses:admin_users_ai_search"), {"query": query}).json()
            self.assertEqual(d["params"]["role"], "student")
            self.assertEqual(d["params"]["status"], "never")
            if g:
                self.assertEqual(d["params"]["group"], str(g.pk))
            self.assertTrue(d["url"].startswith(reverse("courses:admin_users") + "?"))
            self.assertEqual(self.client.get(d["url"]).status_code, 200)
            s = self.client.post(reverse("courses:admin_security_ai")).json()
            self.assertIn(s["level"], ("faible", "modéré", "élevé"))
            self.assertTrue(s["findings"] and s["actions"])
        # L'IA ne peut pas injecter de filtre inconnu
        with mock.patch("courses.llm.llm_configured", return_value=True), \
                mock.patch("courses.llm.chat_json", return_value={"role": "hacker", "status": "never", "level": "XYZ"}):
            d = self.client.post(reverse("courses:admin_users_ai_search"), {"query": "comptes jamais connectés"}).json()
        self.assertEqual(d["params"], {"status": "never"})

    def test_access_rules(self):
        self.client.force_login(self.student)
        self.assertNotEqual(self.client.post(reverse("courses:admin_security_ai")).status_code, 200)
        self.assertNotEqual(self.client.post(reverse("courses:admin_users_ai_search"), {"query": "abc"}).status_code, 200)
        from .models import StudyPair

        others = get_user_model().objects.filter(profile__role="student").exclude(pk=self.student.pk)[:2]
        foreign = StudyPair.objects.create(inviter=others[0], invitee=others[1], status=StudyPair.Status.ACCEPTED)
        self.assertEqual(self.client.post(reverse("courses:pair_ai_plan", args=[foreign.pk]), {"objective": "abcd"}).status_code, 404)
        self.client.force_login(self.admin)
        self.assertNotEqual(self.client.post(reverse("courses:pair_ai_invite", args=[self.student.pk])).status_code, 200)
