"""
Garde-fous de permissions UniSphere.

Règle centrale : Admin affecte des classes (codes de parcours) aux enseignants ;
cette affectation est la seule source de vérité pour ce qu'un enseignant voit
et peut créer. Un cours appartient à une classe, ses ressources aussi.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .forms import CourseForm, ResourceForm
from .models import (
    Course,
    Resource,
    TeacherProgramAssignment,
    UserProfile,
    teacher_assigned_program_codes,
)
from .programs import ensure_departments

User = get_user_model()


def make_user(username, role, level=""):
    user = User.objects.create_user(username=username, password="pw-test-123")
    profile = user.profile
    profile.role = role
    profile.academic_level = level
    profile.save()
    return user


class BaseFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.depts = ensure_departments()
        cls.admin = make_user("admin_t", UserProfile.Role.ADMIN)
        cls.teacher = make_user("teacher_t", UserProfile.Role.TEACHER)
        cls.other_teacher = make_user("teacher_o", UserProfile.Role.TEACHER)
        cls.student_1a = make_user("student_1a", UserProfile.Role.STUDENT, "1A")
        cls.student_2a = make_user("student_2a", UserProfile.Role.STUDENT, "2A")
        TeacherProgramAssignment.objects.create(teacher=cls.teacher, program_code="1A")
        TeacherProgramAssignment.objects.create(
            teacher=cls.other_teacher, program_code="2A"
        )
        cls.course_1a = Course.objects.create(
            title="Algorithmique",
            code="ALG1",
            description="d",
            category=cls.depts["tronc-commun"],
            instructor=cls.teacher,
            level="1A",
            status=Course.Status.PUBLISHED,
        )
        cls.course_2a = Course.objects.create(
            title="Bases de données",
            code="BD2",
            description="d",
            category=cls.depts["tronc-commun"],
            instructor=cls.other_teacher,
            level="2A",
            status=Course.Status.PUBLISHED,
        )

    def course_post_data(self, **overrides):
        data = {
            "title": "Nouveau cours",
            "code": "NEW1",
            "short_description": "",
            "description": "desc",
            "category": self.depts["tronc-commun"].pk,
            "status": Course.Status.DRAFT,
            "is_visible": "on",
            "level": "1A",
            "duration_hours": 21,
            "prerequisites": "",
        }
        data.update(overrides)
        return data


class TeacherClassScopeTests(BaseFixture):
    def setUp(self):
        self.client.force_login(self.teacher)

    def test_my_classes_lists_only_assigned_classes(self):
        resp = self.client.get(reverse("courses:back_course_list"))
        self.assertEqual(resp.status_code, 200)
        codes = [c["code"] for c in resp.context["class_cards"]]
        self.assertEqual(codes, ["1A"])

    def test_opening_unassigned_class_is_refused(self):
        resp = self.client.get(reverse("courses:back_course_list") + "?level=2A")
        self.assertRedirects(resp, reverse("courses:back_course_list"))

    def test_create_form_in_unassigned_class_is_refused(self):
        resp = self.client.get(reverse("courses:back_course_create") + "?level=2A")
        self.assertRedirects(resp, reverse("courses:back_course_list"))

    def test_create_post_in_unassigned_class_creates_nothing(self):
        self.client.post(
            reverse("courses:back_course_create"),
            self.course_post_data(level="2A"),
        )
        self.assertFalse(Course.objects.filter(code="NEW1").exists())

    def test_create_in_current_class_sets_class_automatically(self):
        self.client.post(
            reverse("courses:back_course_create") + "?level=1A",
            self.course_post_data(level="1A"),
        )
        course = Course.objects.get(code="NEW1")
        self.assertEqual(course.level, "1A")
        self.assertEqual(course.instructor, self.teacher)

    def test_cannot_open_another_teachers_course(self):
        resp = self.client.get(
            reverse("courses:back_course_detail", args=[self.course_2a.pk])
        )
        self.assertEqual(resp.status_code, 404)

    def test_course_in_class_no_longer_assigned_is_locked(self):
        TeacherProgramAssignment.objects.create(teacher=self.teacher, program_code="3A")
        TeacherProgramAssignment.objects.filter(
            teacher=self.teacher, program_code="1A"
        ).delete()
        resp = self.client.get(
            reverse("courses:back_course_detail", args=[self.course_1a.pk])
        )
        self.assertRedirects(resp, reverse("courses:back_course_list"))


class AssignmentIsSourceOfTruthTests(BaseFixture):
    def test_removing_all_classes_revokes_access(self):
        """Sans affectation, l'enseignant ne retrouve pas ses classes via ses cours."""
        TeacherProgramAssignment.objects.filter(teacher=self.teacher).delete()
        self.assertEqual(teacher_assigned_program_codes(self.teacher), [])

        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_course_list"))
        self.assertEqual(resp.context["class_cards"], [])
        resp = self.client.get(
            reverse("courses:back_course_detail", args=[self.course_1a.pk])
        )
        self.assertRedirects(resp, reverse("courses:back_course_list"))

    def test_admin_assign_programs_replaces_assignments(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("courses:admin_user_assign_programs", args=[self.teacher.pk]),
            {"programs": ["2A", "3A"]},
        )
        self.assertEqual(
            sorted(teacher_assigned_program_codes(self.teacher)), ["2A", "3A"]
        )

    def test_admin_cannot_give_teacher_a_course_outside_their_classes(self):
        form = CourseForm(
            data=self.course_post_data(level="2A", instructor=self.teacher.pk),
            user=self.admin,
            include_instructor=True,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("level", form.errors)

    def test_admin_can_create_course_in_teachers_class(self):
        form = CourseForm(
            data=self.course_post_data(level="1A", instructor=self.teacher.pk),
            user=self.admin,
            include_instructor=True,
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_admin_course_create_view_rejects_unassigned_class(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("courses:admin_course_create"),
            self.course_post_data(level="2A", instructor=self.teacher.pk),
        )
        self.assertFalse(Course.objects.filter(code="NEW1").exists())


class ResourceFollowsCourseClassTests(BaseFixture):
    def resource_data(self, **overrides):
        data = {
            "title": "Slides",
            "resource_type": Resource.ResourceType.LINK,
            "description": "",
            "url": "https://example.com/slides",
            "target_level": "1A",
            "order": 0,
            "is_visible": "on",
            "publish_mode": "visible",
        }
        data.update(overrides)
        return data

    def test_resource_targeting_another_class_is_rejected(self):
        form = ResourceForm(
            data=self.resource_data(target_level="2A"), course=self.course_1a
        )
        self.assertFalse(form.is_valid())
        self.assertIn("target_level", form.errors)

    def test_resource_in_course_class_is_accepted(self):
        form = ResourceForm(data=self.resource_data(), course=self.course_1a)
        self.assertTrue(form.is_valid(), form.errors)

    def test_standalone_resource_checks_selected_course_class(self):
        form = ResourceForm(
            data=self.resource_data(target_level="2A", course=self.course_1a.pk),
            include_course=True,
            user=self.teacher,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("target_level", form.errors)

    def test_resource_saved_with_mismatched_level_is_realigned(self):
        res = Resource.objects.create(
            course=self.course_1a,
            title="r",
            resource_type=Resource.ResourceType.LINK,
            url="https://example.com",
            target_level="2A",
        )
        self.assertEqual(res.target_level, "1A")

    def test_changing_course_class_moves_its_resources(self):
        res = Resource.objects.create(
            course=self.course_1a,
            title="r",
            resource_type=Resource.ResourceType.LINK,
            url="https://example.com",
        )
        self.course_1a.level = "2A"
        self.course_1a.save()
        res.refresh_from_db()
        self.assertEqual(res.target_level, "2A")


class RoleBoundaryTests(BaseFixture):
    def test_student_is_kept_out_of_studio_and_console(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:back_dashboard"))
        self.assertRedirects(
            resp, reverse("courses:student_dashboard"), fetch_redirect_response=False
        )
        resp = self.client.get(reverse("courses:admin_dashboard"))
        self.assertRedirects(
            resp, reverse("courses:student_dashboard"), fetch_redirect_response=False
        )

    def test_teacher_is_kept_out_of_console(self):
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:admin_users"))
        self.assertRedirects(
            resp, reverse("courses:back_dashboard"), fetch_redirect_response=False
        )

    def test_student_cannot_open_course_of_another_class(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(
            reverse("courses:front_detail", args=[self.course_2a.slug])
        )
        self.assertRedirects(
            resp, reverse("courses:student_dashboard"), fetch_redirect_response=False
        )

    def test_anonymous_is_sent_to_login(self):
        resp = self.client.get(reverse("courses:back_dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp["Location"])


# ─── Progression honnête & certificats ───────────────────────────────────
from .models import (  # noqa: E402
    Certificate,
    Enrollment,
    ExerciseSeries,
    ExerciseSubmission,
    Quiz,
    QuizAttempt,
)
from .smart_features import maybe_issue_certificate, prerequisites_status  # noqa: E402
from .models import ResourceView  # noqa: E402
from .views import _module_progress  # noqa: E402


class HonestProgressTests(BaseFixture):
    """La progression ne reflète que l'activité réellement enregistrée."""

    def setUp(self):
        self.student = self.student_1a
        Enrollment.objects.get_or_create(student=self.student, course=self.course_1a)
        self.res = Resource.objects.create(
            course=self.course_1a, title="Slides",
            resource_type=Resource.ResourceType.LINK, url="https://example.com",
        )

    def open_resource(self):
        ResourceView.objects.get_or_create(student=self.student, resource=self.res)

    def quiz(self, **kw):
        kw.setdefault("is_published", True)
        return Quiz.objects.create(course=self.course_1a, title=kw.pop("title", "Q"), **kw)

    def attempt(self, quiz, passed):
        return QuizAttempt.objects.create(
            quiz=quiz, student=self.student, score=80 if passed else 20, passed=passed
        )

    def test_module_without_any_content_is_not_measurable(self):
        self.res.delete()
        prog = _module_progress(self.student, self.course_1a)
        self.assertFalse(prog["measurable"])
        self.assertEqual(prog["percent"], 0)
        self.assertNotEqual(prog["label"], "Terminé")

    def test_opened_documents_count_but_are_not_an_assessment(self):
        prog = _module_progress(self.student, self.course_1a)
        self.assertTrue(prog["measurable"])
        self.assertEqual((prog["percent"], prog["label"]), (0, "À commencer"))
        self.open_resource()
        prog = _module_progress(self.student, self.course_1a)
        self.assertEqual((prog["percent"], prog["resources_opened"]), (100, 1))
        self.assertFalse(prog["assessed"])

    def test_no_activity_means_zero_progress(self):
        self.quiz()
        prog = _module_progress(self.student, self.course_1a)
        self.assertTrue(prog["measurable"])
        self.assertEqual(prog["percent"], 0)
        self.assertEqual(prog["label"], "À commencer")

    def test_progress_counts_passed_official_quizzes(self):
        q1, q2 = self.quiz(title="Q1"), self.quiz(title="Q2")
        self.attempt(q1, passed=True)
        self.attempt(q2, passed=False)
        prog = _module_progress(self.student, self.course_1a)
        self.assertEqual(prog["percent"], 33)  # 1 élément sur 3 (document non ouvert)
        self.assertEqual(prog["assessment_percent"], 50)
        self.assertEqual(prog["label"], "En cours")

    def test_practice_and_unpublished_quizzes_are_ignored(self):
        official = self.quiz(title="Officiel")
        self.quiz(title="Entraînement", is_practice=True)
        self.quiz(title="Brouillon", is_published=False)
        self.attempt(official, passed=True)
        # même si l'appelant passe tous les quiz publiés, l'entraînement ne compte pas
        prog = _module_progress(
            self.student, self.course_1a, list(self.course_1a.quizzes.filter(is_published=True))
        )
        self.assertEqual(prog["assessment_percent"], 100)
        self.assertEqual(prog["percent"], 50)  # le document n'est pas encore ouvert
        self.assertEqual(prog["quiz_count"], 1)

    def test_submitted_exercise_series_counts_returned_does_not(self):
        ch = self.course_1a.chapters.create(title="Chapitre 1", order=1)
        s1 = ExerciseSeries.objects.create(course=self.course_1a, chapter=ch, title="TP1", is_published=True)
        s2 = ExerciseSeries.objects.create(course=self.course_1a, chapter=ch, title="TP2", is_published=True)
        ExerciseSubmission.objects.create(
            series=s1, student=self.student, status=ExerciseSubmission.Status.SUBMITTED
        )
        ExerciseSubmission.objects.create(
            series=s2, student=self.student, status=ExerciseSubmission.Status.RETURNED
        )
        prog = _module_progress(self.student, self.course_1a)
        self.assertEqual(prog["assessment_percent"], 50)
        self.assertEqual(prog["series_done"], 1)

    def test_not_enrolled_means_no_progress(self):
        q = self.quiz()
        Enrollment.objects.filter(student=self.student).delete()
        self.attempt(q, passed=True)
        self.assertEqual(_module_progress(self.student, self.course_1a)["percent"], 0)

    def test_no_certificate_without_assessment(self):
        self.open_resource()  # module à 100 % mais sans évaluation
        self.assertIsNone(maybe_issue_certificate(self.student, self.course_1a))
        self.client.force_login(self.student)
        self.client.get(reverse("courses:student_certificates"))
        self.assertFalse(Certificate.objects.filter(student=self.student).exists())

    def test_certificate_after_all_assessments_completed(self):
        q = self.quiz()
        self.assertIsNone(maybe_issue_certificate(self.student, self.course_1a))
        self.attempt(q, passed=True)
        self.assertIsNone(maybe_issue_certificate(self.student, self.course_1a))  # document non ouvert
        self.open_resource()
        cert = maybe_issue_certificate(self.student, self.course_1a)
        self.assertIsNotNone(cert)
        self.assertEqual(cert.progress_percent, 100)

    def test_student_pages_render_without_measurable_modules(self):
        self.client.force_login(self.student)
        for name in ("student_dashboard", "student_charts", "front_catalog"):
            self.assertEqual(self.client.get(reverse(f"courses:{name}")).status_code, 200, name)
        resp = self.client.get(reverse("courses:front_detail", args=[self.course_1a.slug]))
        self.assertEqual(resp.status_code, 200)

    def test_unmeasurable_prerequisite_is_satisfied_by_enrollment(self):
        course_2 = Course.objects.create(
            title="Suite", code="SUI1", description="d", category=self.depts["tronc-commun"],
            instructor=self.teacher, level="1A", status=Course.Status.PUBLISHED,
        )
        course_2.required_courses.add(self.course_1a)
        self.assertTrue(prerequisites_status(self.student, course_2)["ok"])
        self.quiz()  # le prérequis devient mesurable et n'est pas encore réussi
        self.assertFalse(prerequisites_status(self.student, course_2)["ok"])


# ─── Phase 3 : coquille, contexte académique, composants ─────────────────
from django.template.loader import render_to_string  # noqa: E402

from .models import Notification, infer_notification_kind  # noqa: E402


class ShellContextTests(BaseFixture):
    def test_teacher_course_page_is_situated_in_its_class(self):
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_course_detail", args=[self.course_1a.pk]))
        self.assertEqual(resp.context["us_space"], "teacher")
        labels = [c["label"] for c in resp.context["us_trail"]]
        self.assertEqual(labels, ["Modules", "1A"])
        self.assertEqual(resp.context["us_current"], self.course_1a.title)
        active = [it["label"] for s in resp.context["us_nav"] for it in s["items"] if it["active"]]
        self.assertEqual(active, ["Modules"])
        self.assertEqual(resp.context["us_quick_action"]["label"], "Créer un module en 1A")
        self.assertContains(resp, 'class="us-context"')

    def test_teacher_section_inside_course(self):
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_course_builder", args=[self.course_1a.pk]))
        self.assertEqual([c["label"] for c in resp.context["us_trail"]], ["Modules", "1A", self.course_1a.title])
        self.assertEqual(resp.context["us_current"], "Éditeur")

    def test_quick_action_without_class_points_to_my_classes(self):
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_dashboard"))
        self.assertEqual(resp.context["us_quick_action"]["url"], reverse("courses:back_course_list"))

    def test_student_module_page_context(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:front_detail", args=[self.course_1a.slug]))
        self.assertEqual(resp.context["us_space"], "student")
        self.assertEqual([c["label"] for c in resp.context["us_trail"]], ["Mes modules"])
        active = [it["label"] for s in resp.context["us_nav"] for it in s["items"] if it["active"]]
        self.assertEqual(active, ["Mes modules"])

    def test_student_nav_has_no_teacher_entries(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:student_dashboard"))
        urls = [it["url"] for s in resp.context["us_nav"] for it in s["items"]]
        self.assertFalse(any(u.startswith("/back/") or u.startswith("/console/") for u in urls))
        self.assertIsNone(resp.context["us_quick_action"])

    def test_admin_user_page_context_and_unread_badge(self):
        Notification.objects.create(recipient=self.admin, title="Info", message="m")
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("courses:admin_user_detail", args=[self.teacher.pk]))
        self.assertEqual(resp.context["us_space"], "admin")
        self.assertEqual([c["label"] for c in resp.context["us_trail"]], ["Utilisateurs"])
        resp = self.client.get(reverse("courses:back_dashboard"))  # admin dans le Studio
        badges = [it["badge"] for s in resp.context["us_nav"] for it in s["items"] if it["badge"]]
        self.assertEqual(badges, [1])


class ComponentRenderTests(BaseFixture):
    def test_components_render_with_real_objects(self):
        res = Resource.objects.create(
            course=self.course_1a, title="Slides", resource_type=Resource.ResourceType.PDF,
            url="https://example.com",
        )
        note = Notification.objects.create(recipient=self.student_1a, title="Nouveau quiz — ALG1", message="m")
        html = render_to_string("partials/components/book.html", {"course": self.course_1a, "href": "/x/"})
        self.assertIn("ALG1", html)
        self.assertIn('data-family="grid"', html)
        html = render_to_string("partials/components/folder.html", {
            "card": {"code": "1A", "label": "1A", "course_count": 2, "student_count": 3,
                     "chapter_count": 4, "readiness": 60, "spines": [0, 1]}, "href": "/y/"})
        self.assertIn("60 % prêt", html)
        html = render_to_string("partials/components/note.html", {"n": note})
        self.assertIn('data-kind="quiz"', html)
        html = render_to_string("partials/components/resource_doc.html", {"r": res, "href": "/z/"})
        self.assertIn("Lire", html)
        html = render_to_string("partials/components/empty_state.html", {"title": "Vide", "icon": "books"})
        self.assertIn("Vide", html)
        self.assertNotIn("us-btn", html)  # pas d'action fournie → pas de bouton


class NotificationKindTests(BaseFixture):
    def test_kind_is_inferred_from_title_prefix(self):
        cases = {
            "Nouveau quiz — INF101": "quiz",
            "Résultat quiz — CC": "result",
            "Certificat — INF101": "milestone",
            "Nouvelle ressource — INF101": "resource",
            "Nouveau module — INF101": "module",
            "Bienvenue en 1A": "announcement",
            "Autre chose": "info",
        }
        for title, kind in cases.items():
            self.assertEqual(infer_notification_kind(title), kind, title)
        n = Notification.objects.create(recipient=self.student_1a, title="Quiz publié — X", message="m")
        self.assertEqual(n.kind, "quiz")

    def test_admin_broadcast_is_an_announcement(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("courses:admin_notifications"),
                         {"title": "Fermeture", "message": "Campus fermé lundi", "audience": "students"})
        kinds = set(Notification.objects.filter(title="Fermeture").values_list("kind", flat=True))
        self.assertEqual(kinds, {"announcement"})


# ─── Phase 4a : Digital Student Desk ─────────────────────────────────────
from datetime import timedelta  # noqa: E402

from django.utils import timezone  # noqa: E402

from . import student_desk as desk  # noqa: E402


class StudentDeskTests(BaseFixture):
    def setUp(self):
        self.s = self.student_1a
        Enrollment.objects.get_or_create(student=self.s, course=self.course_1a)

    def quiz(self, title, days, **kw):
        return Quiz.objects.create(
            course=self.course_1a, title=title, is_published=True,
            due_date=timezone.now() + timedelta(days=days), **kw,
        )

    def test_upcoming_work_lists_only_unfinished_real_deadlines(self):
        soon = self.quiz("Bientôt", 2)
        done = self.quiz("Déjà réussi", 3)
        self.quiz("Entraînement", 1, is_practice=True)
        self.quiz("Passé", -1)
        QuizAttempt.objects.create(quiz=done, student=self.s, score=90, passed=True)
        work = desk.upcoming_work(self.s, [self.course_1a])
        self.assertEqual([w["title"] for w in work], [soon.title])
        self.assertEqual(work[0]["urgency"], "week")

    def test_subtitle_follows_priorities(self):
        self.assertIn("Rien d’urgent", desk.day_subtitle([], 0, 0)["rest"])
        self.assertIn("note", desk.day_subtitle([], 2, 0)["lead"])
        self.quiz("Demain", 0.5)
        work = desk.upcoming_work(self.s, [self.course_1a])
        sub = desk.day_subtitle(work, 5, 0)
        self.assertIn("Demain", sub["lead"])  # l'échéance passe avant les notes

    def test_curriculum_path_marks_current_class(self):
        path = desk.curriculum_path("4A-FINTECH")
        states = {s["title"]: s["state"] for s in path["steps"]}
        self.assertEqual(states["4A-FINTECH"], "here")
        self.assertEqual(states["5A-FINTECH"], "next")
        self.assertEqual(states["1A"], "past")
        self.assertIsNone(desk.curriculum_path(""))

    def test_dashboard_renders_with_and_without_data(self):
        self.client.force_login(self.s)
        resp = self.client.get(reverse("courses:student_dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Rien à rendre")  # état vide honnête
        self.quiz("CC1", 4)
        resp = self.client.get(reverse("courses:student_dashboard"))
        self.assertEqual(resp.context["focus"]["title"], "CC1")
        self.assertContains(resp, "CC1")

    def test_resources_live_in_modules_not_a_separate_page(self):
        self.client.force_login(self.s)
        resp = self.client.get(reverse("courses:student_resources"))
        self.assertRedirects(resp, reverse("courses:front_catalog"))
        resp = self.client.get(reverse("courses:student_dashboard"))
        self.assertNotContains(resp, reverse("courses:student_resources"))

    def test_notes_filter_by_kind_and_open_marks_read(self):
        n = Notification.objects.create(recipient=self.s, title="Nouveau quiz — ALG1", message="m", link="/etudiant/")
        Notification.objects.create(recipient=self.s, title="Bienvenue en 1A", message="m")
        self.client.force_login(self.s)
        resp = self.client.get(reverse("courses:front_notifications") + "?kind=quiz")
        self.assertEqual([x.pk for x in resp.context["unread_list"]], [n.pk])
        self.client.post(reverse("courses:front_notification_read", args=[n.pk]))
        n.refresh_from_db()
        self.assertTrue(n.is_read)



class ResourceOpenTests(BaseFixture):
    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.res = Resource.objects.create(
            course=self.course_1a, title="Doc", resource_type="link", url="https://example.com/doc"
        )

    def test_open_records_view_and_redirects(self):
        self.client.force_login(self.student_1a)
        url = reverse("courses:student_resource_open", args=[self.res.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], "https://example.com/doc")
        self.client.get(url)
        view = ResourceView.objects.get(student=self.student_1a, resource=self.res)
        self.assertEqual(view.open_count, 2)

    def test_other_class_or_hidden_resource_is_refused(self):
        other = Resource.objects.create(course=self.course_2a, title="2A", resource_type="link", url="https://e.com")
        hidden = Resource.objects.create(course=self.course_1a, title="H", resource_type="link",
                                         url="https://e.com/h", is_visible=False)
        self.client.force_login(self.student_1a)
        for r in (other, hidden):
            resp = self.client.get(reverse("courses:student_resource_open", args=[r.pk]))
            self.assertEqual(resp.status_code, 404)
        self.assertFalse(ResourceView.objects.exists())


# ─── Phase 4b : livre du module, quiz, progression ──────────────────────
class ModuleBookTests(BaseFixture):
    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.ch = self.course_1a.chapters.create(title="Bases", order=1)
        self.doc = Resource.objects.create(course=self.course_1a, chapter=self.ch, title="Cours",
                                           resource_type="link", url="https://example.com/c")
        self.quiz = Quiz.objects.create(course=self.course_1a, chapter=self.ch, title="QCM", is_published=True)

    def test_next_item_follows_pedagogical_order(self):
        self.client.force_login(self.student_1a)
        url = reverse("courses:front_detail", args=[self.course_1a.slug])
        book = self.client.get(url).context["book"]
        self.assertEqual(book["next_item"]["label"], "Cours")  # lire avant d'être évalué
        self.assertEqual(book["next_item"]["url"], reverse("courses:student_resource_open", args=[self.doc.pk]))
        self.assertEqual(book["chapters"][0]["state"], "current")
        self.client.get(reverse("courses:student_resource_open", args=[self.doc.pk]))
        book = self.client.get(url).context["book"]
        self.assertEqual(book["next_item"]["label"], "QCM")
        self.assertEqual(book["chapters"][0]["done"], 1)

    def test_teacher_preview_uses_same_book_without_tracking(self):
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_course_preview", args=[self.course_1a.pk]))
        self.assertTemplateUsed(resp, "courses/student/module.html")
        self.assertIsNone(resp.context["book"]["next_item"])
        self.assertNotContains(resp, "/ouvrir/")

    def test_quiz_result_reports_module_progress(self):
        attempt = QuizAttempt.objects.create(quiz=self.quiz, student=self.student_1a, score=100, passed=True)
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:front_quiz_result", args=[self.quiz.pk, attempt.pk]))
        self.assertEqual(resp.context["progress"]["percent"], 50)  # quiz fait, document non ouvert

    def test_progression_page_lists_modules(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:student_charts"))
        self.assertEqual([r["course"].code for r in resp.context["rows"]], ["ALG1"])
        self.assertEqual(resp.context["docs"], (0, 1))


# ─── Phase 5a : Academic Studio ──────────────────────────────────────────
from . import teacher_studio as studio  # noqa: E402


class StudioTests(BaseFixture):
    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.ch = self.course_1a.chapters.create(title="Bases", order=1)

    def test_dashboard_lists_submissions_to_grade_first(self):
        s = ExerciseSeries.objects.create(course=self.course_1a, chapter=self.ch, title="TP", is_published=True)
        ExerciseSubmission.objects.create(series=s, student=self.student_1a,
                                          status=ExerciseSubmission.Status.SUBMITTED, submitted_at=timezone.now())
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_dashboard"))
        self.assertEqual(resp.context["to_grade_count"], 1)
        self.assertIn("rendu", resp.context["subtitle"]["lead"])
        self.assertContains(resp, "Corriger")

    def test_attention_flags_empty_quiz_and_published_empty_module(self):
        Quiz.objects.create(course=self.course_1a, title="Vide", is_published=True)
        kinds = {a["kind"] for a in studio.attention(self.teacher)}
        self.assertIn("quiz", kinds)
        Course.objects.create(title="Vide", code="VID1", description="d", category=self.depts["tronc-commun"],
                              instructor=self.teacher, level="1A", status=Course.Status.PUBLISHED)
        self.assertIn("empty", {a["kind"] for a in studio.attention(self.teacher)})

    def test_deadline_participation_is_real(self):
        q = Quiz.objects.create(course=self.course_1a, title="CC", is_published=True,
                                due_date=timezone.now() + timedelta(days=2))
        d = studio.upcoming_deadlines(self.teacher)[0]
        self.assertEqual((d["done"], d["enrolled"]), (0, 1))
        QuizAttempt.objects.create(quiz=q, student=self.student_1a, score=50, passed=False)
        d = studio.upcoming_deadlines(self.teacher)[0]
        self.assertEqual(d["done"], 1)

    def test_class_folders_only_assigned_classes(self):
        codes = [c["code"] for c in studio.class_cards(self.teacher)]
        self.assertEqual(codes, ["1A"])
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_course_list") + "?level=1A")
        self.assertContains(resp, 'class="st-book"')
        self.assertContains(resp, "data-toggle-visibility")

    def test_students_grouped_by_class_with_progress(self):
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_classroom") + "?vue=tableau")
        cl = resp.context["classes"][0]
        self.assertEqual(cl["code"], "1A")
        self.assertEqual([r["student"].username for r in cl["rows"]], ["student_1a"])


# ─── Phase 5b : page module enseignant, bibliothèque, Centre de quiz ────
class StudioPagesTests(BaseFixture):
    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.ch = self.course_1a.chapters.create(title="Bases", order=1)
        self.doc = Resource.objects.create(course=self.course_1a, chapter=self.ch, title="Cours",
                                           resource_type="link", url="https://example.com/c")
        self.quiz = Quiz.objects.create(course=self.course_1a, chapter=self.ch, title="QCM", is_published=True)
        self.client.force_login(self.teacher)

    def test_module_page_follows_the_class(self):
        ResourceView.objects.create(student=self.student_1a, resource=self.doc)
        QuizAttempt.objects.create(quiz=self.quiz, student=self.student_1a, score=90, passed=True)
        resp = self.client.get(reverse("courses:back_course_detail", args=[self.course_1a.pk]))
        items = {it["label"]: it["stat"]["label"] for b in resp.context["follow"]["chapters"] for it in b["items"]}
        self.assertEqual(items["Cours"], "1/1 l’ont ouvert")
        self.assertTrue(items["QCM"].startswith("1/1 réussi"))
        self.assertContains(resp, 'id="chapitres"')

    def test_library_grouped_class_then_module(self):
        resp = self.client.get(reverse("courses:back_resource_library"))
        g = resp.context["groups"]
        self.assertEqual(g[0]["code"], "1A")
        self.assertEqual([r.title for r in g[0]["courses"][0]["resources"]], ["Cours"])

    def test_quiz_center_hides_student_practice_quizzes(self):
        Quiz.objects.create(course=self.course_1a, title="Entraînement élève", is_published=True,
                            is_practice=True, created_by=self.student_1a)
        resp = self.client.get(reverse("courses:back_quizzes"))
        titles = [x.title for cl in resp.context["groups"] for c in cl["courses"] for x in c["quizzes"]]
        self.assertEqual(titles, ["QCM"])


class ControlCenterTests(BaseFixture):
    """Phase 6 : salles de classe, vestiaire des enseignants, affectations par classe."""

    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.ch = self.course_1a.chapters.create(title="Bases", order=1)
        self.doc = Resource.objects.create(course=self.course_1a, chapter=self.ch, title="Cours",
                                           resource_type="link", url="https://example.com/c")
        self.quiz = Quiz.objects.create(course=self.course_1a, chapter=self.ch, title="QCM", is_published=True)

    def test_admin_only(self):
        self.client.force_login(self.teacher)
        for name, args in [("admin_classes", []), ("admin_class_detail", ["1A"]), ("admin_teacher_lockers", [])]:
            resp = self.client.get(reverse(f"courses:{name}", args=args))
            self.assertNotEqual(resp.status_code, 200, name)

    def test_classes_overview_counts_real_students(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("courses:admin_classes"))
        self.assertEqual(resp.status_code, 200)
        classes = {c["code"]: c for d in resp.context["departments"] for c in d["classes"]}
        self.assertEqual(classes["1A"]["student_count"], 1)
        self.assertEqual([t.pk for t in classes["1A"]["teachers"]], [self.teacher.pk])
        self.assertIn("Aucun enseignant affecté", classes["3IA"]["warnings"])

    def test_classroom_desk_and_student_card(self):
        ResourceView.objects.create(student=self.student_1a, resource=self.doc)
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("courses:admin_class_detail", args=["1A"]))
        self.assertEqual(resp.status_code, 200)
        room = resp.context["room"]
        self.assertEqual([s["pk"] for s in room["students"]], [self.student_1a.pk])
        card = room["students"][0]
        self.assertEqual(card["average"], 50)  # 1 document ouvert sur 2 éléments publiés
        self.assertEqual(card["state"], "active")
        self.assertEqual(card["last_activity"]["what"], "a ouvert un document")
        self.assertContains(resp, f'data-card="st-{self.student_1a.pk}"')
        self.assertContains(resp, f'id="card-st-{self.student_1a.pk}"')
        self.assertContains(resp, f'id="card-te-{self.teacher.pk}"')

    def test_unknown_class_redirects(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("courses:admin_class_detail", args=["ZZZ"]))
        self.assertRedirects(resp, reverse("courses:admin_classes"))

    def test_assign_teachers_to_class(self):
        self.client.force_login(self.admin)
        url = reverse("courses:admin_class_assign", args=["1A"])
        resp = self.client.post(url, {"teachers": [str(self.other_teacher.pk), str(self.student_1a.pk)]})
        self.assertRedirects(resp, reverse("courses:admin_class_detail", args=["1A"]))
        holders = set(TeacherProgramAssignment.objects.filter(program_code="1A").values_list("teacher", flat=True))
        # L'étudiant est ignoré ; l'ancien enseignant est retiré, avec un avertissement (il garde ALG1)
        self.assertEqual(holders, {self.other_teacher.pk})
        msgs = [str(m) for m in resp.wsgi_request._messages]
        self.assertTrue(any("garde des modules" in m for m in msgs))
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_locker_room_teacher_card(self):
        Enrollment.objects.get_or_create(student=self.student_2a, course=self.course_2a)
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("courses:admin_teacher_lockers"))
        self.assertEqual(resp.status_code, 200)
        coats = {c["pk"]: c for c in resp.context["coats"]}
        t = coats[self.teacher.pk]
        self.assertEqual([c["code"] for c in t["classes"]], ["1A"])
        self.assertEqual(t["students_reached"], 1)
        self.assertEqual(t["quiz_count"], 1)
        self.assertEqual(t["departments"], ["tronc-commun"])
        self.assertContains(resp, 'class="cc-coat"')

    def test_teacher_classroom_view_is_scoped(self):
        Enrollment.objects.get_or_create(student=self.student_2a, course=self.course_2a)
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_classroom") + "?vue=salle")
        self.assertEqual(resp.status_code, 200)
        rooms = resp.context["rooms"]
        self.assertEqual([r["code"] for r in rooms], ["1A"])
        self.assertEqual([s["pk"] for s in rooms[0]["students"]], [self.student_1a.pk])
        self.assertEqual(rooms[0]["students"][0]["email"], "")  # pas de coordonnées privées côté Studio
        self.assertNotContains(resp, self.student_2a.username)


class ControlRoomTests(BaseFixture):
    """Phase 6b : vue d'ensemble admin, listes Modules et Utilisateurs."""

    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.doc = Resource.objects.create(course=self.course_1a, title="Cours",
                                           resource_type="link", url="https://example.com/c")
        self.client.force_login(self.admin)

    def test_window_lit_only_with_real_activity(self):
        resp = self.client.get(reverse("courses:admin_dashboard"))
        classes = {c["code"]: c for d in resp.context["departments"] for c in d["classes"]}
        self.assertEqual(classes["1A"]["window"], "dim")
        self.assertEqual(classes["3IA"]["window"], "empty")
        self.assertEqual(resp.context["pulse"]["total"], 0)
        ResourceView.objects.create(student=self.student_1a, resource=self.doc)
        resp = self.client.get(reverse("courses:admin_dashboard"))
        classes = {c["code"]: c for d in resp.context["departments"] for c in d["classes"]}
        self.assertEqual(classes["1A"]["window"], "lit")
        self.assertEqual(resp.context["kpi"]["students_active"], 1)
        self.assertEqual(resp.context["pulse"]["days"][-1]["docs"], 1)

    def test_attention_lists_classes_without_teacher(self):
        resp = self.client.get(reverse("courses:admin_dashboard"))
        titles = [a["title"] for a in resp.context["attention_items"]]
        self.assertTrue(any("sans enseignant affecté" in t for t in titles))

    def test_courses_grouped_and_filtered(self):
        resp = self.client.get(reverse("courses:admin_courses") + "?classe=2A")
        codes = [c.code for d in resp.context["groups"] for cl in d["classes"] for c in cl["courses"]]
        self.assertEqual(codes, ["BD2"])
        TeacherProgramAssignment.objects.filter(teacher=self.teacher).delete()
        resp = self.client.get(reverse("courses:admin_courses"))
        alg = [c for d in resp.context["groups"] for cl in d["classes"] for c in cl["courses"] if c.code == "ALG1"][0]
        self.assertTrue(alg.off_assignment)

    def test_status_change_keeps_filters(self):
        nxt = reverse("courses:admin_courses") + "?classe=1A"
        resp = self.client.post(reverse("courses:admin_course_status", args=[self.course_1a.pk]),
                                {"status": "draft", "next": nxt})
        self.assertRedirects(resp, nxt)
        resp = self.client.post(reverse("courses:admin_course_status", args=[self.course_1a.pk]),
                                {"status": "published", "next": "https://evil.example/"})
        self.assertRedirects(resp, reverse("courses:admin_courses"))

    def test_users_inactive_filter(self):
        self.student_2a.is_active = False
        self.student_2a.save()
        # Filtre de la gestion des utilisateurs (paramètre « status »)
        resp = self.client.get(reverse("courses:admin_users") + "?status=inactive")
        self.assertEqual([u.username for u in resp.context["users"]], ["student_2a"])


class StudentRecordTests(BaseFixture):
    """Résultats (relevé de notes) et certificats : données réelles uniquement."""

    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.ch = self.course_1a.chapters.create(title="Bases", order=1)
        self.doc = Resource.objects.create(course=self.course_1a, chapter=self.ch, title="Cours",
                                           resource_type="link", url="https://example.com/c")
        self.quiz = Quiz.objects.create(course=self.course_1a, chapter=self.ch, title="QCM",
                                        is_published=True, passing_score=60)
        self.series = ExerciseSeries.objects.create(course=self.course_1a, chapter=self.ch, title="TP1",
                                                    is_published=True, max_score=20)
        self.client.force_login(self.student_1a)

    def _record(self):
        resp = self.client.get(reverse("courses:student_results"))
        self.assertEqual(resp.status_code, 200)
        return resp

    def test_empty_states_are_honest(self):
        resp = self._record()
        m = resp.context["modules"][0]
        self.assertEqual(m["quizzes"][0]["state"], "todo")
        self.assertEqual(m["series"][0]["state"], "todo")
        self.assertIsNone(resp.context["summary"]["best_avg"])
        self.assertEqual(resp.context["history"], [])

    def test_attempt_trail_and_grade(self):
        QuizAttempt.objects.create(quiz=self.quiz, student=self.student_1a, score=40, passed=False)
        QuizAttempt.objects.create(quiz=self.quiz, student=self.student_1a, score=80, passed=True)
        ExerciseSubmission.objects.create(series=self.series, student=self.student_1a,
                                          status=ExerciseSubmission.Status.GRADED, score=15,
                                          teacher_feedback="Bien", submitted_at=timezone.now(),
                                          graded_at=timezone.now())
        resp = self._record()
        q = resp.context["modules"][0]["quizzes"][0]
        self.assertEqual((q["state"], q["best"], q["count"]), ("passed", 80, 2))
        self.assertEqual([t["score"] for t in q["trail"]], [40, 80])
        s = resp.context["modules"][0]["series"][0]
        self.assertEqual((s["state"], s["percent"]), ("graded", 75))
        self.assertEqual(resp.context["summary"]["series_avg"], 75)
        self.assertEqual(len(resp.context["history"]), 3)
        self.assertContains(resp, "Bien")

    def test_practice_quiz_kept_out_of_official_record(self):
        p = Quiz.objects.create(course=self.course_1a, title="Entraînement", is_published=True,
                                is_practice=True, created_by=self.student_1a)
        QuizAttempt.objects.create(quiz=p, student=self.student_1a, score=100, passed=True)
        resp = self._record()
        m = resp.context["modules"][0]
        self.assertEqual([q["obj"].pk for q in m["practice"]], [p.pk])
        self.assertEqual(resp.context["summary"]["quiz_passed"], 0)

    def test_certificate_path_lists_what_is_missing(self):
        resp = self.client.get(reverse("courses:student_certificates"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(list(resp.context["certificates"]), [])
        path = resp.context["paths"][0]
        self.assertEqual(path["missing"], ["1 quiz à réussir", "1 série à rendre", "1 document à ouvrir"])

    def test_certificate_issued_only_when_complete(self):
        ResourceView.objects.create(student=self.student_1a, resource=self.doc)
        QuizAttempt.objects.create(quiz=self.quiz, student=self.student_1a, score=90, passed=True)
        ExerciseSubmission.objects.create(series=self.series, student=self.student_1a,
                                          status=ExerciseSubmission.Status.SUBMITTED, submitted_at=timezone.now())
        resp = self.client.get(reverse("courses:student_certificates"))
        certs = list(resp.context["certificates"])
        self.assertEqual(len(certs), 1)
        self.assertEqual(resp.context["paths"], [])
        detail = self.client.get(reverse("courses:student_certificate_detail", args=[certs[0].pk]))
        self.assertContains(detail, certs[0].code)
        self.client.force_login(self.student_2a)
        other = self.client.get(reverse("courses:student_certificate_detail", args=[certs[0].pk]))
        self.assertEqual(other.status_code, 404)


class StudioEditingPagesTests(BaseFixture):
    """Pile de copies, bureau de correction, lecture d'un quiz, constructeur."""

    def setUp(self):
        from .models import Choice, Question

        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.other = make_user("student_1b", UserProfile.Role.STUDENT, "1A")
        Enrollment.objects.get_or_create(student=self.other, course=self.course_1a)
        self.ch = self.course_1a.chapters.create(title="Bases", order=1)
        self.series = ExerciseSeries.objects.create(course=self.course_1a, chapter=self.ch, title="TP1",
                                                    is_published=True, max_score=20,
                                                    due_date=timezone.now() - timedelta(days=3))
        now = timezone.now()
        self.sub1 = ExerciseSubmission.objects.create(series=self.series, student=self.student_1a,
                                                      status=ExerciseSubmission.Status.SUBMITTED,
                                                      submitted_at=now - timedelta(days=1))
        self.sub2 = ExerciseSubmission.objects.create(series=self.series, student=self.other,
                                                      status=ExerciseSubmission.Status.SUBMITTED,
                                                      submitted_at=now - timedelta(days=5))
        self.quiz = Quiz.objects.create(course=self.course_1a, chapter=self.ch, title="QCM", is_published=True)
        self.q1 = Question.objects.create(quiz=self.quiz, text="2+2 ?", points=1)
        self.good = Choice.objects.create(question=self.q1, text="4", is_correct=True)
        self.bad = Choice.objects.create(question=self.q1, text="5", is_correct=False)
        self.client.force_login(self.teacher)

    def test_series_pile_and_late_flag(self):
        resp = self.client.get(reverse("courses:back_series_detail", args=[self.series.pk]))
        self.assertEqual(resp.status_code, 200)
        st = resp.context["stats"]
        self.assertEqual((st["enrolled"], st["handed"], st["to_grade"]), (2, 2, 2))
        self.assertEqual(resp.context["first_to_grade"].pk, self.sub2.pk)  # le plus ancien rendu d'abord
        self.assertTrue(resp.context["submissions"][1].late_label.startswith("en retard"))
        self.assertEqual(resp.context["submissions"][0].late_label, "")

    def test_grade_then_next_copy(self):
        url = reverse("courses:back_submission_grade", args=[self.sub2.pk])
        resp = self.client.get(url)
        self.assertTrue(resp.context["has_next"])
        resp = self.client.post(url, {"score": "14,5", "teacher_feedback": "Bien", "action": "grade", "then": "next"})
        self.assertRedirects(resp, reverse("courses:back_submission_grade", args=[self.sub1.pk]))
        self.sub2.refresh_from_db()
        self.assertEqual((self.sub2.status, self.sub2.score), ("graded", 14.5))
        resp = self.client.post(reverse("courses:back_submission_grade", args=[self.sub1.pk]),
                                {"score": "25", "action": "grade"})
        self.sub1.refresh_from_db()
        self.assertEqual(self.sub1.status, "submitted")  # note hors barème refusée

    def test_other_teacher_cannot_grade(self):
        self.client.force_login(self.other_teacher)
        resp = self.client.get(reverse("courses:back_submission_grade", args=[self.sub1.pk]))
        self.assertEqual(resp.status_code, 404)

    def test_quiz_question_reading(self):
        QuizAttempt.objects.create(quiz=self.quiz, student=self.student_1a, score=100, passed=True,
                                   answers={str(self.q1.pk): str(self.good.pk)})
        QuizAttempt.objects.create(quiz=self.quiz, student=self.other, score=0, passed=False,
                                   answers={str(self.q1.pk): str(self.bad.pk)})
        resp = self.client.get(reverse("courses:back_quiz_detail", args=[self.quiz.pk]))
        ins = resp.context["insights"]
        q = ins["questions"][0]
        self.assertEqual(q["rate"], 50)
        self.assertEqual([c["n"] for c in q["choices"]], [1, 1])
        self.assertEqual(ins["passed_students"], 1)
        self.assertEqual(ins["missing"], [])

    def test_builder_renders_sprite_icons(self):
        resp = self.client.get(reverse("courses:back_course_builder", args=[self.course_1a.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-type="quiz"')
        self.assertNotContains(resp, "🧠")


class StudentTeachersTests(BaseFixture):
    """Vestiaire côté étudiant : ses enseignants seulement, fiche publique."""

    def setUp(self):
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.teacher.first_name, self.teacher.last_name = "Amel", "Trabelsi"
        self.teacher.email = "amel.trabelsi@esprit.tn"
        self.teacher.save()
        self.teacher.profile.phone = "+216 99 000 000"
        self.teacher.profile.save()
        # Enseignant affecté à 1A, sans module publié pour la classe
        self.helper = make_user("teacher_h", UserProfile.Role.TEACHER)
        TeacherProgramAssignment.objects.create(teacher=self.helper, program_code="1A")
        # Module en brouillon : son enseignant ne doit pas apparaître
        self.ghost = make_user("teacher_g", UserProfile.Role.TEACHER)
        Course.objects.create(title="Brouillon", code="DRF1", description="d", category=self.depts["tronc-commun"],
                              instructor=self.ghost, level="1A", status=Course.Status.DRAFT)

    def test_lists_only_the_students_teachers(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:student_teachers"))
        self.assertEqual(resp.status_code, 200)
        pks = [c["pk"] for c in resp.context["coats"]]
        self.assertIn(self.teacher.pk, pks)
        self.assertIn(self.helper.pk, pks)
        self.assertNotIn(self.other_teacher.pk, pks)   # enseigne en 2A seulement
        self.assertNotIn(self.ghost.pk, pks)           # module non publié
        self.assertEqual(pks[0], self.teacher.pk)      # enseignants avec modules d'abord

    def test_public_card_content(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:student_teachers"))
        coat = next(c for c in resp.context["coats"] if c["pk"] == self.teacher.pk)
        self.assertEqual(coat["status"], "Enseignant")
        self.assertTrue(coat["in_my_class"])
        self.assertEqual([m["course"].code for m in coat["modules"]], ["ALG1"])
        self.assertTrue(coat["modules"][0]["enrolled"])
        self.assertContains(resp, f'data-card="prof-{self.teacher.pk}"')
        self.assertContains(resp, f'id="card-prof-{self.teacher.pk}"')
        self.assertContains(resp, "Amel")
        self.assertContains(resp, "Trabelsi")
        self.assertContains(resp, "mailto:amel.trabelsi@esprit.tn")
        self.assertNotContains(resp, "+216 99 000 000")  # le téléphone reste privé
        helper = next(c for c in resp.context["coats"] if c["pk"] == self.helper.pk)
        self.assertEqual(helper["modules"], [])

    def test_students_only_and_nav_entry(self):
        self.client.force_login(self.teacher)
        self.assertNotEqual(self.client.get(reverse("courses:student_teachers")).status_code, 200)
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:student_dashboard"))
        self.assertContains(resp, reverse("courses:student_teachers"))

    def test_empty_state_without_teachers(self):
        lone = make_user("student_5gc", UserProfile.Role.STUDENT, "5GC")
        self.client.force_login(lone)
        resp = self.client.get(reverse("courses:student_teachers"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["coats"], [])
        self.assertContains(resp, "Aucun enseignant pour l’instant")


# ─── Ressources dans la page module · ressources au formulaire · post-it · étagère ───
import shutil  # noqa: E402
import tempfile  # noqa: E402

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import override_settings  # noqa: E402

from .models import Notification  # noqa: E402
from .module_book import resource_viewer  # noqa: E402


_TMP_MEDIA = tempfile.mkdtemp(prefix="unisphere-test-media-")


@override_settings(MEDIA_ROOT=_TMP_MEDIA)
class InlineResourcesTests(BaseFixture):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        from .models import Enrollment

        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.pdf = Resource.objects.create(
            course=self.course_1a, title="Poly", resource_type="pdf",
            file=SimpleUploadedFile("poly.pdf", b"%PDF-1.4 test", content_type="application/pdf"),
        )
        self.yt = Resource.objects.create(
            course=self.course_1a, title="Cours filmé", resource_type="video",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

    def test_viewer_kind_per_format(self):
        self.assertEqual(resource_viewer(self.pdf)["kind"], "pdf")
        self.assertEqual(resource_viewer(self.yt)["src"], "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")
        site = Resource(course=self.course_1a, title="S", resource_type="link", url="https://example.com/page")
        self.assertEqual(resource_viewer(site)["kind"], "none")
        deck = Resource(pk=999, course=self.course_1a, title="D", resource_type="presentation", file="resources/c.pptx")
        self.assertEqual(resource_viewer(deck), {"kind": "none", "src": "", "ext": "pptx"})

    def test_module_page_embeds_readers(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:front_detail", args=[self.course_1a.slug]))
        self.assertContains(resp, 'aria-controls="mb-reader-%d"' % self.pdf.pk)
        self.assertContains(resp, 'data-src="%s"' % reverse("courses:resource_file", args=[self.pdf.pk]))
        self.assertContains(resp, "youtube-nocookie.com/embed/dQw4w9WgXcQ")

    def test_inline_file_served_same_origin_and_seen_counts(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:resource_file", args=[self.pdf.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["X-Frame-Options"], "SAMEORIGIN")
        self.assertTrue(resp["Content-Disposition"].startswith("inline"))
        resp.close()
        self.assertFalse(ResourceView.objects.exists())  # lire le fichier ne compte pas seul
        self.client.post(reverse("courses:student_resource_seen", args=[self.pdf.pk]))
        self.assertEqual(ResourceView.objects.get(student=self.student_1a).resource, self.pdf)

    def test_inline_file_refused_to_other_class_and_other_teacher(self):
        self.client.force_login(self.student_2a)
        self.assertEqual(self.client.get(reverse("courses:resource_file", args=[self.pdf.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("courses:student_resource_seen", args=[self.pdf.pk])).status_code, 404)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(reverse("courses:resource_file", args=[self.pdf.pk])).status_code, 404)
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:resource_file", args=[self.pdf.pk]))
        self.assertEqual(resp.status_code, 200)
        resp.close()


class CourseFormResourcesTests(BaseFixture):
    def setUp(self):
        self.client.force_login(self.teacher)

    def rows(self, *rows):
        data = {"res-TOTAL_FORMS": str(len(rows)), "res-INITIAL_FORMS": "0",
                "res-MIN_NUM_FORMS": "0", "res-MAX_NUM_FORMS": "30"}
        for i, row in enumerate(rows):
            for k, v in row.items():
                data[f"res-{i}-{k}"] = v
        return data

    def test_create_module_with_resources_on_same_page(self):
        data = self.course_post_data()
        data.update(self.rows(
            {"resource_type": "video", "title": "Intro", "url": "https://youtu.be/dQw4w9WgXcQ"},
            {"resource_type": "document", "title": "", "url": ""},  # ligne vide ignorée
        ))
        self.client.post(reverse("courses:back_course_create") + "?level=1A", data)
        course = Course.objects.get(code="NEW1")
        self.assertEqual([(r.title, r.target_level) for r in course.resources.all()], [("Intro", "1A")])

    def test_incomplete_row_blocks_save_with_message(self):
        data = self.course_post_data()
        data.update(self.rows({"resource_type": "pdf", "title": "Poly", "url": ""}))
        resp = self.client.post(reverse("courses:back_course_create") + "?level=1A", data)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ajoutez un fichier ou un lien.")
        self.assertFalse(Course.objects.filter(code="NEW1").exists())

    def test_edit_adds_resource_and_notifies_class(self):
        from .models import Enrollment

        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        data = self.course_post_data(title="Algorithmique", code="ALG1", status=Course.Status.PUBLISHED)
        data.update(self.rows({"resource_type": "link", "title": "Visualgo", "url": "https://visualgo.net"}))
        self.client.post(reverse("courses:back_course_edit", args=[self.course_1a.pk]), data)
        self.assertTrue(self.course_1a.resources.filter(title="Visualgo").exists())
        self.assertTrue(Notification.objects.filter(recipient=self.student_1a, title__startswith="Nouvelle ressource").exists())

    def test_form_shows_resource_section(self):
        resp = self.client.get(reverse("courses:back_course_edit", args=[self.course_1a.pk]))
        self.assertContains(resp, "Chapitres et ressources")
        self.assertContains(resp, 'name="res-TOTAL_FORMS"')


class StickyNotesAndShelfTests(BaseFixture):
    def test_notifications_page_is_a_sticky_board(self):
        Notification.objects.create(recipient=self.student_1a, title="Nouveau quiz — ALG1", message="m")
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:front_notifications"))
        self.assertContains(resp, "us-notes sn-board")
        self.assertContains(resp, 'data-kind="quiz"')

    def test_catalog_is_a_bookshelf_with_real_counts(self):
        from .models import Enrollment

        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        Resource.objects.create(course=self.course_1a, title="Visible", resource_type="link", url="https://e.com")
        Resource.objects.create(course=self.course_1a, title="Masqué", resource_type="link", url="https://e.com/h", is_visible=False)
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:front_catalog"))
        self.assertContains(resp, "data-bookshelf")
        self.assertContains(resp, 'data-bs-open="bs-card-%d"' % self.course_1a.pk)
        self.assertContains(resp, "<dt>Documents</dt><dd>1</dd>", html=False)
        self.assertNotContains(resp, reverse("courses:back_course_list"))


# ─── Messagerie étudiant ↔ enseignant ───────────────────────────────────
from .models import Conversation, Message  # noqa: E402


@override_settings(MEDIA_ROOT=_TMP_MEDIA)
class MessagingTests(BaseFixture):
    def setUp(self):
        from .models import Enrollment

        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.start_url = reverse("courses:messages_start", args=[self.teacher.pk])

    def send_first(self, **extra):
        self.client.force_login(self.student_1a)
        data = {"body": "Bonjour, une question sur le TP 2"}
        data.update(extra)
        return self.client.post(self.start_url, data, HTTP_X_REQUESTED_WITH="fetch")

    def test_student_writes_only_to_own_teachers(self):
        self.client.force_login(self.student_1a)
        ok = self.client.get(reverse("courses:messages_with_teacher", args=[self.teacher.pk]))
        self.assertEqual(ok.status_code, 200)
        self.assertContains(ok, "Votre premier message")
        self.assertEqual(self.client.get(reverse("courses:messages_with_teacher", args=[self.other_teacher.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("courses:messages_start", args=[self.other_teacher.pk]), {"body": "x"}).status_code, 404)
        self.assertFalse(Conversation.objects.exists())  # ouvrir la page ne crée rien

    def test_first_message_creates_thread_and_one_notification(self):
        resp = self.send_first()
        self.assertTrue(resp.json()["ok"])
        conv = Conversation.objects.get(student=self.student_1a, teacher=self.teacher)
        self.client.post(reverse("courses:messages_send", args=[conv.pk]), {"body": "Et une autre"})
        self.assertEqual(conv.messages.count(), 2)
        notes = Notification.objects.filter(recipient=self.teacher, kind="message")
        self.assertEqual(notes.count(), 1)  # une note non lue par conversation, pas une par message

    def test_teacher_receives_replies_and_read_receipts_are_real(self):
        self.send_first()
        conv = Conversation.objects.get()
        self.client.force_login(self.teacher)
        inbox = self.client.get(reverse("courses:messages_inbox"))
        self.assertRedirects(inbox, reverse("courses:messages_thread", args=[conv.pk]))
        page = self.client.get(reverse("courses:messages_thread", args=[conv.pk]))
        self.assertContains(page, "Bonjour, une question sur le TP 2")
        self.client.post(reverse("courses:messages_send", args=[conv.pk]), {"body": "Voici la correction"})
        # côté étudiant : 1 non lu dans le menu, et son message est marqué « Lu »
        self.client.force_login(self.student_1a)
        dash = self.client.get(reverse("courses:student_dashboard"))
        self.assertContains(dash, 'aria-label="1 non lue"')
        poll = self.client.get(reverse("courses:messages_poll", args=[conv.pk]) + "?after=0").json()
        self.assertIn("Voici la correction", poll["html"])
        self.assertIn('data-seen="1"', poll["html"])

    def test_outsiders_cannot_read_thread_or_files(self):
        self.send_first(attachment=SimpleUploadedFile("serie2.pdf", b"%PDF-1.4", content_type="application/pdf"))
        conv = Conversation.objects.get()
        msg = conv.messages.get()
        self.assertEqual((msg.kind, msg.attachment_name), ("file", "serie2.pdf"))
        for outsider in (self.student_2a, self.other_teacher):
            self.client.force_login(outsider)
            self.assertEqual(self.client.get(reverse("courses:messages_thread", args=[conv.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("courses:message_attachment", args=[msg.pk])).status_code, 404)
            self.assertEqual(self.client.post(reverse("courses:messages_send", args=[conv.pk]), {"body": "x"}).status_code, 404)
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:message_attachment", args=[msg.pk]))
        self.assertEqual(resp.status_code, 200)
        resp.close()

    def test_voice_note_and_rejected_file(self):
        resp = self.send_first(body="", voice="1", duration="12",
                               attachment=SimpleUploadedFile("vocal.webm", b"\x1a\x45\xdf\xa3", content_type="audio/webm"))
        self.assertTrue(resp.json()["ok"])
        msg = Message.objects.get()
        self.assertEqual((msg.kind, msg.duration_seconds), ("voice", 12))
        self.assertIn("0:12", resp.json()["html"])
        bad = self.client.post(reverse("courses:messages_send", args=[msg.conversation_id]),
                               {"attachment": SimpleUploadedFile("virus.exe", b"MZ")}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(Message.objects.count(), 1)

    def test_entry_points_and_admin_excluded(self):
        self.client.force_login(self.student_1a)
        page = self.client.get(reverse("courses:student_teachers"))
        self.assertContains(page, reverse("courses:messages_with_teacher", args=[self.teacher.pk]))
        self.assertContains(page, reverse("courses:messages_inbox"))  # entrée du menu
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("courses:messages_inbox")).status_code, 302)


class MessagingEmailTests(BaseFixture):
    """L'e-mail part à l'adresse du compte tenue par la gestion des utilisateurs."""

    def setUp(self):
        from django.core.cache import cache

        from .models import Enrollment

        cache.clear()
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.teacher.email = "prof.ancien@esprit.tn"
        self.teacher.save()
        self.student_1a.email = "etu@esprit.tn"
        self.student_1a.save()
        self.url = reverse("courses:messages_email", args=[self.teacher.pk])

    def post(self, **data):
        payload = {"subject": "Question TP", "body": "Bonjour, une question."}
        payload.update(data)
        return self.client.post(self.url, payload, HTTP_X_REQUESTED_WITH="fetch")

    def test_panel_and_mail_follow_the_user_account(self):
        from django.core import mail

        self.client.force_login(self.student_1a)
        page = self.client.get(reverse("courses:messages_with_teacher", args=[self.teacher.pk]))
        self.assertContains(page, "prof.ancien@esprit.tn")
        # L'admin change l'adresse dans la gestion des utilisateurs → reprise immédiate
        self.teacher.email = "prof.nouveau@esprit.tn"
        self.teacher.save()
        page = self.client.get(reverse("courses:messages_with_teacher", args=[self.teacher.pk]))
        self.assertContains(page, "prof.nouveau@esprit.tn")
        self.assertNotContains(page, "prof.ancien@esprit.tn")
        resp = self.post(copy="1")
        self.assertTrue(resp.json()["ok"])
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ["prof.nouveau@esprit.tn"])
        self.assertEqual(sent.reply_to, ["etu@esprit.tn"])
        self.assertEqual(sent.cc, ["etu@esprit.tn"])
        self.assertIn("Question TP", sent.subject)

    def test_only_own_teachers_and_validation(self):
        from django.core import mail

        self.client.force_login(self.student_1a)
        other = self.client.post(reverse("courses:messages_email", args=[self.other_teacher.pk]),
                                 {"subject": "x", "body": "y"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(other.status_code, 404)
        self.assertEqual(self.post(subject="").status_code, 400)
        self.teacher.email = ""
        self.teacher.save()
        self.assertEqual(self.post().status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_teacher_can_email_own_student_and_rate_limit(self):
        from . import messaging

        self.client.force_login(self.teacher)
        url = reverse("courses:messages_email", args=[self.student_1a.pk])
        ok = {"subject": "s", "body": "b"}
        for _ in range(messaging.MAIL_PER_HOUR):
            self.assertEqual(self.client.post(url, ok, HTTP_X_REQUESTED_WITH="fetch").status_code, 200)
        self.assertEqual(self.client.post(url, ok, HTTP_X_REQUESTED_WITH="fetch").status_code, 429)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.post(url, ok).status_code, 404)  # pas son étudiant


# ─── Studio : salle 3D, bibliothèque des modules, chapitres imbriqués, quiz IA ───
class StudioBooksAndChaptersTests(BaseFixture):
    def setUp(self):
        from .models import Enrollment

        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.client.force_login(self.teacher)

    def rows(self, *rows):
        data = {"res-TOTAL_FORMS": str(len(rows)), "res-INITIAL_FORMS": "0",
                "res-MIN_NUM_FORMS": "0", "res-MAX_NUM_FORMS": "30"}
        for i, row in enumerate(rows):
            for k, v in row.items():
                data[f"res-{i}-{k}"] = v
        return data

    def test_students_default_is_3d_classroom_with_real_book_piles(self):
        resp = self.client.get(reverse("courses:back_classroom"))
        self.assertEqual(resp.context["view"], "salle")
        self.assertContains(resp, "data-c3-stage")
        s = resp.context["rooms"][0]["students"][0]
        # aucune activité : progression 0 % mesurée → aucun livre, jamais de chiffre inventé
        self.assertEqual(len(s["books"]), round(s["average"] / 10) if s["average"] is not None else 0)
        self.assertContains(resp, 'data-card="st-%d"' % self.student_1a.pk)

    def test_modules_page_is_a_library_of_class_shelves(self):
        resp = self.client.get(reverse("courses:back_course_list"))
        self.assertContains(resp, "data-ml-library")
        shelf = resp.context["class_cards"][0]
        self.assertEqual(shelf["code"], "1A")
        self.assertEqual([c.pk for c in shelf["books"]], [self.course_1a.pk])
        self.assertContains(resp, reverse("courses:back_course_detail", args=[self.course_1a.pk]))
        self.assertNotContains(resp, reverse("courses:back_course_detail", args=[self.course_2a.pk]))
        nav = [it["label"] for s in resp.context["us_nav"] for it in s["items"] if it["active"]]
        self.assertEqual(nav, ["Modules"])

    def test_create_module_with_chapters_and_resources_inside(self):
        data = self.course_post_data()
        data.update({"chap_key": ["n1", "n2", "n3"], "chap_title": ["Bases", "", "Boucles"]})
        data.update(self.rows(
            {"resource_type": "link", "title": "Cours 1", "url": "https://example.com/1", "chapter_key": "n1"},
            {"resource_type": "link", "title": "Plan", "url": "https://example.com/p", "chapter_key": ""},
            {"resource_type": "document", "title": "", "url": "", "chapter_key": "n3"},  # ligne vide ignorée
        ))
        resp = self.client.post(reverse("courses:back_course_create") + "?level=1A", data)
        course = Course.objects.get(code="NEW1")
        self.assertRedirects(resp, reverse("courses:back_course_detail", args=[course.pk]) + "#chapitres",
                             fetch_redirect_response=False)
        # « n2 » sans titre ni ressource n'est pas créé ; l'ordre saisi est gardé
        self.assertEqual([c.title for c in course.chapters.order_by("order")], ["Bases", "Boucles"])
        self.assertEqual(course.resources.get(title="Cours 1").chapter.title, "Bases")
        self.assertIsNone(course.resources.get(title="Plan").chapter)

    def test_untitled_chapter_with_a_resource_gets_a_default_title(self):
        data = self.course_post_data()
        data.update({"chap_key": ["n1"], "chap_title": [""]})
        data.update(self.rows({"resource_type": "link", "title": "TP", "url": "https://example.com/tp", "chapter_key": "n1"}))
        self.client.post(reverse("courses:back_course_create") + "?level=1A", data)
        ch = Course.objects.get(code="NEW1").chapters.get()
        self.assertEqual(ch.title, "Chapitre 1")
        self.assertEqual(ch.resources.get().title, "TP")

    def test_edit_adds_resource_into_existing_chapter_only_for_own_chapters(self):
        mine = self.course_1a.chapters.create(title="Existant", order=1)
        foreign = self.course_2a.chapters.create(title="Autre", order=1)
        data = self.course_post_data(title=self.course_1a.title, code=self.course_1a.code)
        data.update(self.rows(
            {"resource_type": "link", "title": "Ajout", "url": "https://example.com/a", "chapter_key": f"c{mine.pk}"},
            {"resource_type": "link", "title": "Pirate", "url": "https://example.com/b", "chapter_key": f"c{foreign.pk}"},
        ))
        self.client.post(reverse("courses:back_course_edit", args=[self.course_1a.pk]), data)
        self.assertEqual(self.course_1a.resources.get(title="Ajout").chapter, mine)
        self.assertIsNone(self.course_1a.resources.get(title="Pirate").chapter)  # jamais rangé chez un autre
        resp = self.client.get(reverse("courses:back_course_edit", args=[self.course_1a.pk]))
        self.assertContains(resp, f'data-chap="c{mine.pk}"')

    @override_settings(OPENAI_API_KEY="")
    def test_ai_quiz_targets_the_chapter_and_respects_question_count(self):
        ch = self.course_1a.chapters.create(title="Variables", order=1)
        for i in range(6):
            Resource.objects.create(course=self.course_1a, chapter=ch, title=f"Doc {i}", resource_type="link",
                                    url=f"https://example.com/{i}", description="Une variable stocke une valeur. " * 3)
        hub = self.client.get(reverse("courses:back_course_detail", args=[self.course_1a.pk]))
        self.assertContains(hub, "data-aiq")
        self.assertContains(hub, "Quiz auto")  # sans clé : on ne prétend pas utiliser l'IA
        resp = self.client.post(reverse("courses:back_generate_quiz", args=[self.course_1a.pk]),
                                {"chapter": ch.pk, "n_questions": "3"})
        quiz = Quiz.objects.filter(course=self.course_1a).latest("id")
        self.assertRedirects(resp, reverse("courses:back_quiz_detail", args=[quiz.pk]), fetch_redirect_response=False)
        self.assertEqual(quiz.chapter, ch)
        self.assertFalse(quiz.is_published)
        self.assertLessEqual(quiz.questions.count(), 3)

    def test_ai_quiz_refuses_other_teachers_module(self):
        resp = self.client.post(reverse("courses:back_generate_quiz", args=[self.course_2a.pk]), {"n_questions": "5"})
        self.assertEqual(resp.status_code, 404)

    def test_new_chapter_from_hub_returns_to_it(self):
        hub = reverse("courses:back_course_detail", args=[self.course_1a.pk])
        resp = self.client.post(reverse("courses:back_chapter_create", args=[self.course_1a.pk]),
                                {"title": "Fonctions", "next": hub})
        ch = self.course_1a.chapters.get(title="Fonctions")
        self.assertRedirects(resp, f"{hub}#ch-{ch.pk}", fetch_redirect_response=False)
        evil = self.client.post(reverse("courses:back_chapter_create", args=[self.course_1a.pk]),
                                {"title": "X", "next": "https://evil.example/"})
        self.assertEqual(evil["Location"], reverse("courses:back_course_builder", args=[self.course_1a.pk]))


class ChapterEditNestedTests(BaseFixture):
    def setUp(self):
        self.client.force_login(self.teacher)
        self.ch = self.course_1a.chapters.create(title="Bases", order=1)

    def rows(self, *rows):
        data = {"res-TOTAL_FORMS": str(len(rows)), "res-INITIAL_FORMS": "0",
                "res-MIN_NUM_FORMS": "0", "res-MAX_NUM_FORMS": "30"}
        for i, row in enumerate(rows):
            for k, v in row.items():
                data[f"res-{i}-{k}"] = v
        return data

    def test_chapter_edit_adds_resources_and_new_chapters_at_once(self):
        url = reverse("courses:back_chapter_edit", args=[self.ch.pk])
        page = self.client.get(url)
        self.assertContains(page, f'data-chap="c{self.ch.pk}"')
        self.assertContains(page, "data-chap-add")
        data = {"title": "Bases de Python", "chap_key": ["n1"], "chap_title": ["Fonctions"]}
        data.update(self.rows(
            {"resource_type": "link", "title": "Doc ici", "url": "https://example.com/1", "chapter_key": f"c{self.ch.pk}"},
            {"resource_type": "link", "title": "Doc nouveau", "url": "https://example.com/2", "chapter_key": "n1"},
        ))
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        self.ch.refresh_from_db()
        self.assertEqual(self.ch.title, "Bases de Python")
        self.assertEqual(self.course_1a.resources.get(title="Doc ici").chapter, self.ch)
        new = self.course_1a.chapters.get(title="Fonctions")
        self.assertGreater(new.order, self.ch.order)
        self.assertEqual(self.course_1a.resources.get(title="Doc nouveau").chapter, new)

    def test_chapter_edit_with_incomplete_resource_saves_nothing(self):
        url = reverse("courses:back_chapter_edit", args=[self.ch.pk])
        data = {"title": "Renommé", "chap_key": ["n1"], "chap_title": ["Fonctions"]}
        data.update(self.rows({"resource_type": "pdf", "title": "Poly", "url": "", "chapter_key": "n1"}))
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ajoutez un fichier ou un lien.")
        self.assertContains(resp, 'value="Fonctions"')  # le nouveau chapitre saisi est conservé
        self.ch.refresh_from_db()
        self.assertEqual(self.ch.title, "Bases")
        self.assertFalse(self.course_1a.chapters.filter(title="Fonctions").exists())

    def test_other_teacher_cannot_edit_chapter(self):
        self.client.force_login(self.other_teacher)
        resp = self.client.post(reverse("courses:back_chapter_edit", args=[self.ch.pk]), {"title": "X"})
        self.assertEqual(resp.status_code, 404)

    def test_module_form_renames_existing_chapter_and_adds_one(self):
        data = self.course_post_data(title=self.course_1a.title, code=self.course_1a.code)
        data.update({f"chap_rename_{self.ch.pk}": "Les bases", "chap_key": ["n1"], "chap_title": ["Boucles"]})
        data.update(self.rows({"resource_type": "link", "title": "TP boucles", "url": "https://example.com/b", "chapter_key": "n1"}))
        self.client.post(reverse("courses:back_course_edit", args=[self.course_1a.pk]), data)
        self.ch.refresh_from_db()
        self.assertEqual(self.ch.title, "Les bases")
        self.assertEqual(self.course_1a.resources.get(title="TP boucles").chapter.title, "Boucles")


class SidebarGroupsTests(BaseFixture):
    def test_each_team_has_its_own_part_and_account_stays_flat(self):
        from .navigation import build_nav, group_nav

        expected = {
            "student": ["Cours et ressources", "Vie étudiante", "Projets d'équipe"],
            "teacher": ["Cours et ressources", "Suivi des étudiants", "Projets d'équipe"],
            "admin": ["Cours et ressources", "Utilisateurs", "Sécurité", "Vie étudiante", "Projets d'équipe"],
        }
        for space, parts in expected.items():
            blocks = group_nav(build_nav(space, "profile", perms={"use_matching"}))
            grouped = [b for b in blocks if b["group"]]
            self.assertEqual([b["group"]["label"] for b in grouped], parts)
            flat = [s["title"] for b in blocks if not b["group"] for s in b["sections"]]
            self.assertEqual(flat, ["", "Compte"])  # « Tableau de bord » en tête, puis Compte

    def test_section_entries_are_active_only_on_their_section(self):
        from .navigation import build_nav

        def active(params):
            nav = build_nav("student", "student_dashboard", params=params)
            return [it["label"] for s in nav for it in s["items"] if it["active"]]

        self.assertEqual(active({}), ["Tableau de bord"])
        self.assertEqual(active({"section": "clubs"}), ["Clubs"])
        self.assertEqual(active({"section": "events"}), ["Événements"])

    def test_group_open_on_its_pages_closed_elsewhere(self):
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse("courses:back_classroom"))
        self.assertContains(resp, '<details class="us-nav-group" data-group="cours" open>', html=False)
        resp = self.client.get(reverse("courses:profile"))
        self.assertContains(resp, '<details class="us-nav-group" data-group="cours">', html=False)


class UserCoursesSyncTests(BaseFixture):
    """Comptes gérés par la gestion des utilisateurs ↔ inscriptions et classes des cours."""

    def test_admin_created_student_is_enrolled_in_their_class_at_once(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("courses:admin_user_create"), {
            "first_name": "Nour", "last_name": "Test", "email": "nour.test@esprit.tn", "role": "student",
            "academic_level": "2A", "password": "Etu@UniSphere2026", "password_confirm": "Etu@UniSphere2026",
            "is_active": "on",
        })
        user = User.objects.get(email="nour.test@esprit.tn")
        self.assertEqual(list(user.enrollments.values_list("course__code", flat=True)), ["BD2"])

    def test_admin_created_teacher_has_no_student_enrollment(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("courses:admin_user_create"), {
            "first_name": "Sami", "last_name": "Prof", "email": "sami.prof@esprit.tn", "role": "teacher",
            "password": "Prof@UniSphere2026", "password_confirm": "Prof@UniSphere2026", "is_active": "on",
        })
        self.assertFalse(User.objects.get(email="sami.prof@esprit.tn").enrollments.exists())

    def test_class_change_moves_modules_and_keeps_history(self):
        from .models import Enrollment

        Enrollment.objects.create(student=self.student_1a, course=self.course_1a)
        profile = self.student_1a.profile
        profile.academic_level = "2A"
        profile.save()
        self.assertEqual(list(self.student_1a.enrollments.values_list("course__code", flat=True)), ["BD2"])

    def test_group_referent_gets_the_class_in_the_studio(self):
        from .models import StudentGroup, teacher_assigned_program_codes

        group = StudentGroup.objects.create(name="3IA-1", program="3IA", academic_year=StudentGroup.current_year())
        group.teachers.add(self.teacher)
        self.assertIn("3IA", teacher_assigned_program_codes(self.teacher))

    def test_check_sync_reports_and_fixes(self):
        from .models import Enrollment
        from .sync import sync_report

        Enrollment.objects.create(student=self.student_1a, course=self.course_2a)  # autre classe
        Enrollment.objects.create(student=self.teacher, course=self.course_1a)  # enseignant inscrit
        bad = {e["code"]: e["items"] for e in sync_report()}
        self.assertTrue(bad["foreign_enrollment"])
        self.assertTrue(bad["staff_enrolled"])
        self.assertTrue(bad["missing_enrollment"])  # student_1a n'a pas ALG1
        sync_report(fix=True)
        after = {e["code"]: e["items"] for e in sync_report()}
        for code in ("foreign_enrollment", "staff_enrolled", "missing_enrollment"):
            self.assertEqual(after[code], [], code)

    def test_teacher_public_card_shows_professional_profile(self):
        p = self.teacher.profile
        p.department, p.grade, p.office, p.specialties = "info", "ma", "Bloc E 204", "IA, BD"
        p.save()
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:student_teachers"))
        self.assertContains(resp, "Maître assistant")
        self.assertContains(resp, "Bloc E 204")


class OverviewBandTests(BaseFixture):
    """Vue d'ensemble commune en haut des trois tableaux de bord : chiffres réels, par rôle."""

    def _tiles(self, user, space):
        from .overview import build_overview

        ov = build_overview(user, space)
        return {t["label"]: t for part in ov["parts"] for t in part["tiles"]}, [p["key"] for p in ov["parts"]]

    def test_student_overview_counts_their_class_modules_only(self):
        from .models import assign_modules_for_student

        assign_modules_for_student(self.student_1a)
        tiles, parts = self._tiles(self.student_1a, "student")
        self.assertEqual(parts, ["cours", "projets", "vie", "compte"])
        self.assertEqual(tiles["Modules suivis"]["value"], 1)
        self.assertEqual(tiles["Mes clubs"]["value"], 0)

    def test_teacher_overview_lists_assigned_classes_and_students(self):
        from .models import assign_modules_for_student

        assign_modules_for_student(self.student_1a)
        tiles, parts = self._tiles(self.teacher, "teacher")
        self.assertEqual(parts, ["cours", "suivi", "projets", "compte"])
        self.assertEqual(tiles["Classes affectées"]["value"], 1)
        self.assertEqual(tiles["Mes étudiants"]["value"], 1)
        self.assertEqual(tiles["Modules publiés"]["meter"], 100)

    def test_admin_overview_reports_sync_state(self):
        tiles, parts = self._tiles(self.admin, "admin")
        self.assertEqual(parts, ["utilisateurs", "cours", "projets", "vie"])
        self.assertEqual(tiles["Comptes"]["value"], User.objects.count())
        # student_1a et student_2a ne sont pas encore inscrits : écart signalé.
        self.assertNotEqual(tiles["Synchro comptes ↔ cours"]["value"], "OK")
        from .sync import sync_report

        # Le matricule ne s'invente pas : on le renseigne, le reste se répare seul.
        UserProfile.objects.filter(user=self.student_1a).update(student_id="231JMT0001")
        UserProfile.objects.filter(user=self.student_2a).update(student_id="231JMT0002")
        sync_report(fix=True)
        tiles, _ = self._tiles(self.admin, "admin")
        self.assertEqual(tiles["Synchro comptes ↔ cours"]["value"], "OK")

    def test_band_is_rendered_on_the_three_dashboards(self):
        for user, url, title in [
            (self.student_1a, "courses:student_dashboard", "Votre semaine"),
            (self.teacher, "courses:back_dashboard", "Votre studio"),
            (self.admin, "courses:admin_dashboard", "Le campus"),
        ]:
            self.client.force_login(user)
            html = self.client.get(reverse(url)).content.decode()
            self.assertIn('data-ov', html, url)
            self.assertIn(title, html, url)

    def test_band_hidden_on_student_clubs_section(self):
        self.client.force_login(self.student_1a)
        html = self.client.get(reverse("courses:student_dashboard") + "?section=clubs").content.decode()
        self.assertNotIn("data-ov-space", html)


def _pdf_bytes(paragraphs):
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    buf = io.BytesIO()
    ss = getSampleStyleSheet()
    SimpleDocTemplate(buf, pagesize=A4).build([Paragraph(t, ss["Normal"]) for t in paragraphs])
    return buf.getvalue()


_AI_MEDIA = __import__("tempfile").mkdtemp(prefix="us-ai-tests-")


@__import__("django.test", fromlist=["override_settings"]).override_settings(MEDIA_ROOT=_AI_MEDIA)
@override_settings(OPENAI_API_KEY="")  # jamais d'appel réel, même si .env contient une clé
class AiStudioTests(BaseFixture):
    """Atelier IA : tuteur (questions, captures, PDF) et résumés (chapitre ou fichier, 4 formats)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from .models import CourseChapter, assign_modules_for_student

        cls.chapter_1a = CourseChapter.objects.create(course=cls.course_1a, title="Piles et files", order=1)
        cls.chapter_2a = CourseChapter.objects.create(course=cls.course_2a, title="Jointures SQL", order=1)
        assign_modules_for_student(cls.student_1a)
        cls.pdf = _pdf_bytes([
            f"Une pile est une structure LIFO : le dernier élément empilé est le premier dépilé (exemple {i}). "
            "La complexité de push et de pop est constante. Une file est une structure FIFO utilisée pour "
            "ordonnancer des tâches." for i in range(12)
        ])

    def upload(self, name="serie.pdf", content=None, ctype="application/pdf"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile(name, self.pdf if content is None else content, ctype)

    # ─── Rendu Markdown ───
    def test_markdown_is_escaped_and_keeps_formulas(self):
        from .ai_markdown import render_markdown

        html = render_markdown("<script>alert(1)</script> **gras** et $a*b*c$\n\n```python\nx = 1 < 2\n```")
        self.assertNotIn("<script>", html)
        self.assertIn("<strong>gras</strong>", html)
        self.assertIn("$a*b*c$", html)
        self.assertIn('<pre data-lang="python"><code>x = 1 &lt; 2</code></pre>', html)

    # ─── Lecture des PDF ───
    def test_pdf_text_is_extracted(self):
        import io

        from .ai_files import extract_pdf_text

        text, pages = extract_pdf_text(io.BytesIO(self.pdf))
        self.assertGreaterEqual(pages, 1)
        self.assertIn("structure LIFO", text)
        self.assertIn("dépilé", text)

    # ─── Tuteur ───
    def test_tutor_without_key_says_so_and_reads_the_pdf(self):
        from .models import AiConversation

        self.client.force_login(self.student_1a)
        r = self.client.post(reverse("courses:ai_tutor_send"), {
            "message": "Aide-moi pour l’exercice 1", "mode": "hint", "attachment": self.upload(),
        }, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200)
        conv = AiConversation.objects.get(user=self.student_1a)
        user_msg, reply = conv.messages.all()
        self.assertEqual(conv.mode, "hint")
        self.assertIn("structure LIFO", user_msg.extracted_text)
        self.assertEqual(reply.engine, "offline")
        self.assertIn("OPENAI_API_KEY", reply.content)
        self.assertIn("ait-msg--assistant", r.json()["html"])

    def test_tutor_rejects_unsupported_files(self):
        self.client.force_login(self.student_1a)
        r = self.client.post(reverse("courses:ai_tutor_send"), {
            "message": "?", "attachment": self.upload("virus.exe", b"MZ...", "application/octet-stream"),
        }, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Formats acceptés", r.json()["error"])

    def test_tutor_with_llm_sends_mode_history_and_image(self):
        from unittest import mock

        from PIL import Image

        from .models import AiConversation

        calls = []

        def fake(messages, **kw):
            calls.append((messages, kw))
            return "**Étape 1** : poser $x = 2$."

        img = __import__("io").BytesIO()
        Image.new("RGB", (40, 30), "white").save(img, "PNG")
        self.client.force_login(self.student_1a)
        with mock.patch("courses.llm.llm_configured", return_value=True), \
                mock.patch("courses.llm.chat_messages", side_effect=fake):
            self.client.post(reverse("courses:ai_tutor_send"), {
                "message": "Résous l’exercice", "mode": "solve", "course": self.course_1a.pk,
                "attachment": self.upload("capture.png", img.getvalue(), "image/png"),
            })
            conv = AiConversation.objects.get(user=self.student_1a)
            self.client.post(reverse("courses:ai_tutor_send"), {"message": "Et la suite ?", "conversation": conv.pk})
        first, second = calls
        system = first[0][0]["content"]
        self.assertIn("RÉSOUDRE PAS À PAS", system)
        self.assertIn("ALG1", system)  # module de référence dans le contexte
        self.assertEqual(first[0][-1]["content"][1]["type"], "image_url")
        self.assertTrue(first[1]["model"])  # modèle multimodal
        self.assertEqual([m["role"] for m in second[0][1:]], ["user", "assistant", "user"])
        self.assertEqual(conv.messages.last().engine, "llm")

    def test_conversations_are_private(self):
        from .models import AiConversation

        conv = AiConversation.objects.create(user=self.student_1a, title="x")
        self.client.force_login(self.student_2a)
        self.assertEqual(self.client.get(reverse("courses:ai_tutor_thread", args=[conv.pk])).status_code, 404)

    # ─── Résumés ───
    def test_pdf_summary_offline_is_extractive_and_downloads(self):
        from .models import AiSummary

        self.client.force_login(self.student_1a)
        r = self.client.post(reverse("courses:ai_summaries"), {
            "source": "file", "fmt": "pdf", "length": "short", "file": self.upload("cours.pdf"),
        })
        summary = AiSummary.objects.get(owner=self.student_1a)
        self.assertRedirects(r, reverse("courses:ai_summary_detail", args=[summary.pk]))
        self.assertEqual(summary.engine, "extractive")
        self.assertTrue(summary.data["sections"])
        self.assertTrue(summary.data["mindmap"]["children"])
        # chaque point est une phrase réelle de la source
        self.assertTrue(all("structure" in p or "complexité" in p or "file" in p
                            for sec in summary.data["sections"] for p in sec["points"]))
        for view in ("mindmap", "sheet", "bullets", "pdf"):
            self.assertEqual(self.client.get(reverse("courses:ai_summary_detail", args=[summary.pk]), {"vue": view}).status_code, 200)
        pdf = self.client.get(reverse("courses:ai_summary_pdf", args=[summary.pk]))
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_chapter_summary_with_llm_is_normalized(self):
        import json
        from unittest import mock

        from .models import AiSummary

        payload = {
            "title": "Piles et files", "overview": "Deux structures linéaires.",
            "sections": [{"title": "Piles", "points": ["LIFO", "push / pop en O(1)"]}, {"title": "Files", "points": ["FIFO"]}],
            "key_terms": [{"term": "LIFO", "definition": "Last In, First Out"}],
            "formulas": [], "review_questions": ["Qu’est-ce qu’une pile ?"],
            "mindmap": {"label": "Structures", "children": [{"label": "Piles", "children": [{"label": "LIFO", "children": [{"label": "trop profond"}]}]}]},
        }
        self.client.force_login(self.student_1a)
        with mock.patch("courses.llm.llm_configured", return_value=True), \
                mock.patch("courses.llm.chat_messages", return_value=json.dumps(payload)) as chat:
            self.client.post(reverse("courses:ai_summaries"), {
                "source": "chapter", "chapter": self.chapter_1a.pk, "fmt": "mindmap", "length": "standard",
            })
        summary = AiSummary.objects.get(owner=self.student_1a)
        self.assertEqual(summary.engine, "llm")
        self.assertEqual(summary.chapter, self.chapter_1a)
        self.assertIn("Piles et files", chat.call_args[0][0][1]["content"])
        leaf = summary.data["mindmap"]["children"][0]["children"][0]
        self.assertEqual(leaf["children"], [])  # profondeur bornée à 3 niveaux

    def test_student_cannot_summarize_another_class_chapter(self):
        from .models import AiSummary

        self.client.force_login(self.student_1a)
        self.client.post(reverse("courses:ai_summaries"), {"source": "chapter", "chapter": self.chapter_2a.pk, "fmt": "sheet"})
        self.assertFalse(AiSummary.objects.exists())

    def test_teacher_publishes_summary_to_own_chapter_only(self):
        from .models import AiSummary

        data = {"title": "Piles", "overview": "Résumé.", "sections": [{"title": "Piles", "points": ["LIFO"]}], "key_terms": []}
        mine = AiSummary.objects.create(owner=self.teacher, source_kind="chapter", chapter=self.chapter_1a,
                                        course=self.course_1a, source_name="x", title="Piles", data=data)
        self.client.force_login(self.teacher)
        self.client.post(reverse("courses:ai_summary_publish", args=[mine.pk]))
        self.chapter_1a.refresh_from_db()
        self.assertIn("• LIFO", self.chapter_1a.summary)
        self.assertIn("1A", self.chapter_1a.summary_by_level)
        foreign = AiSummary.objects.create(owner=self.teacher, source_kind="chapter", chapter=self.chapter_2a,
                                           course=self.course_2a, source_name="x", title="SQL", data=data)
        self.assertEqual(self.client.post(reverse("courses:ai_summary_publish", args=[foreign.pk])).status_code, 404)

    def test_atelier_ia_in_sidebar_for_students_and_teachers(self):
        for user in (self.student_1a, self.teacher):
            self.client.force_login(user)
            html = self.client.get(reverse("courses:ai_summaries")).content.decode()
            self.assertIn("Tuteur IA", html)
            self.assertIn("Résumés IA", html)




class PersonalRecommendationTests(BaseFixture):
    """Recommandations : fondées sur l'activité réelle de l'étudiant dans sa classe."""

    def setUp(self):
        from .models import CourseChapter, Enrollment
        Enrollment.objects.get_or_create(student=self.student_1a, course=self.course_1a)
        self.chapter = CourseChapter.objects.create(course=self.course_1a, title="Tris", order=1)
        self.docs = [
            Resource.objects.create(course=self.course_1a, chapter=self.chapter, title=f"Doc {i}",
                                    resource_type=Resource.ResourceType.LINK, url="https://example.com", order=i)
            for i in range(2)
        ]
        self.quiz = Quiz.objects.create(course=self.course_1a, chapter=self.chapter, title="QCM tris",
                                        is_published=True, passing_score=60)

    def recos(self):
        from .recommendations import personal_recommendations
        from .views import _module_progress
        card = {"course": self.course_1a, "progress": _module_progress(self.student_1a, self.course_1a)}
        return personal_recommendations(self.student_1a, [card])

    def test_no_activity_suggests_starting_with_first_document(self):
        recs, learner = self.recos()
        self.assertEqual([r["kind"] for r in recs], ["start"])
        self.assertIn("Doc 0", recs[0]["reason"])
        self.assertEqual(learner["assessed"], 0)

    def test_failed_quiz_comes_first_with_its_score(self):
        QuizAttempt.objects.create(quiz=self.quiz, student=self.student_1a, score=20, passed=False)
        recs, learner = self.recos()
        self.assertEqual(recs[0]["kind"], "retry")
        self.assertIn("20 %", recs[0]["reason"])
        self.assertEqual(learner["weak"][0][0], self.course_1a)

    def test_chapter_read_suggests_its_quiz(self):
        for doc in self.docs:
            ResourceView.objects.create(student=self.student_1a, resource=doc)
        kinds = [r["kind"] for r in self.recos()[0]]
        self.assertIn("quiz", kinds)

    def test_dashboard_shows_recommendations(self):
        self.client.force_login(self.student_1a)
        resp = self.client.get(reverse("courses:student_dashboard"))
        self.assertContains(resp, "Recommandé pour vous")
        self.assertContains(resp, "Commencer ALG1")
