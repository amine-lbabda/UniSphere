"""
Données de démonstration UniSphere.

Idempotent et non destructif : la commande ajoute ou met à jour les comptes,
cours, chapitres et affectations de démo (repérés par identifiant / code de
cours), sans supprimer ce qui a été créé à la main dans l'application.
Le programme lui-même est décrit dans _curriculum.py.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from courses.models import (
    Choice,
    Course,
    CourseChapter,
    Notification,
    Question,
    Quiz,
    Resource,
    TeacherProgramAssignment,
    UserProfile,
    assign_modules_for_student,
)
from courses.programs import PROGRAM_LABELS, department_slug_for_level, ensure_departments

from ._curriculum import CURRICULUM, DRAFT_CODES, STUDENTS, TEACHERS

ADMIN_PASSWORD = "Admin@2024"
TEACHER_PASSWORD = "edu2024"
STUDENT_PASSWORD = "etu2024"


class Command(BaseCommand):
    help = (
        "Comptes de démo + programme complet (cours et chapitres) pour toutes "
        "les classes : 1A…5A Info, EM, GC. Ne supprime rien."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        unknown = set(CURRICULUM) - set(PROGRAM_LABELS)
        if unknown:
            raise ValueError(f"Classes inconnues dans _curriculum.py : {unknown}")

        teachers_g, _ = Group.objects.get_or_create(name="Enseignants")
        students_g, _ = Group.objects.get_or_create(name="Etudiants")

        self.stdout.write("Comptes…")
        self.upsert_user(
            "admin", ADMIN_PASSWORD, "Admin", "UniSphere",
            role=UserProfile.Role.ADMIN, superuser=True,
        )
        teachers = {
            username: self.upsert_user(
                username, TEACHER_PASSWORD, first, last,
                role=UserProfile.Role.TEACHER, staff=True, groups=[teachers_g],
            )
            for username, first, last in TEACHERS
        }
        students = [
            self.upsert_user(
                username, STUDENT_PASSWORD, first, last,
                role=UserProfile.Role.STUDENT, program=level,
                student_id=matricule, groups=[students_g],
            )
            for username, first, last, level, matricule in STUDENTS
        ]

        self.stdout.write("Cours et chapitres…")
        departments = ensure_departments()
        now = timezone.now()
        courses = {}
        n_chapters = 0
        for level, entries in CURRICULUM.items():
            for code, title, teacher, hours, short, description, chapters in entries:
                course = Course.objects.filter(code=code).first() or Course(code=code)
                is_draft = code in DRAFT_CODES
                course.title = title
                course.short_description = short
                course.description = description
                course.category = departments[department_slug_for_level(level)]
                course.instructor = teachers[teacher]
                course.level = level
                course.duration_hours = hours
                course.status = (
                    Course.Status.DRAFT if is_draft else Course.Status.PUBLISHED
                )
                course.is_visible = not is_draft
                if not is_draft and not course.published_at:
                    course.published_at = now
                course.save()
                courses[code] = course

                # L'enseignant doit être affecté à la classe de ses cours.
                TeacherProgramAssignment.objects.get_or_create(
                    teacher=course.instructor, program_code=level
                )
                for order, chapter_title in enumerate(chapters, start=1):
                    chapter, _ = CourseChapter.objects.get_or_create(
                        course=course, title=chapter_title, defaults={"order": order}
                    )
                    if chapter.order != order:
                        chapter.order = order
                        chapter.save(update_fields=["order"])
                    n_chapters += 1

        self.seed_sample_content(courses)

        for student in students:
            assign_modules_for_student(student)

        self.notify(
            students[0], "Bienvenue en 1A",
            "Les modules du tronc commun 1A vous ont été affectés automatiquement.",
            Notification.Level.SUCCESS, "/etudiant/",
        )
        self.notify(
            teachers["enseignant"], "Academic Studio",
            "Vos classes sont affectées par l’administration : ouvrez une classe "
            "pour gérer ses cours.",
            Notification.Level.INFO, "/back/modules/",
        )

        self.stdout.write(self.style.SUCCESS(
            f"Terminé : {len(courses)} cours, {n_chapters} chapitres, "
            f"{len(CURRICULUM)} classes, {len(teachers)} enseignants, "
            f"{len(students)} étudiants."
        ))

    # ─── helpers ───────────────────────────────────────────

    def upsert_user(self, username, password, first, last, *, role, program="",
                    student_id="", staff=False, superuser=False, groups=None):
        User = get_user_model()
        user, created = User.objects.get_or_create(username=username)
        user.set_password(password)
        user.first_name = first
        user.last_name = last
        user.email = f"{username}@unisphere.local"
        user.is_staff = staff or superuser
        user.is_superuser = superuser
        user.is_active = True
        user.save()
        if groups:
            user.groups.set(groups)
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = role
        profile.academic_level = program
        profile.student_id = student_id
        profile.save()
        self.stdout.write(
            f"  · {username} [{role}] {program or '—'} "
            f"({'créé' if created else 'mis à jour'})"
        )
        return user

    def notify(self, user, title, message, level, link):
        Notification.objects.get_or_create(
            recipient=user, title=title,
            defaults={"message": message, "level": level, "link": link},
        )

    def seed_sample_content(self, courses):
        """Quelques ressources (liens publics réels) et un quiz d'exemple."""
        samples = [
            ("INF101", "Types, variables et expressions",
             "Tutoriel officiel Python", Resource.ResourceType.LINK,
             "https://docs.python.org/fr/3/tutorial/", True),
            ("INF101", "Types, variables et expressions",
             "Vidéo — Variables", Resource.ResourceType.VIDEO,
             "https://www.youtube.com/watch?v=rfscVS0vtbw", False),
            ("IA320", "Préparation des données",
             "Cours ML — intro", Resource.ResourceType.LINK,
             "https://scikit-learn.org/stable/tutorial/basic/tutorial.html", True),
            ("INF320", "Back-end avec Django",
             "Tutoriel officiel Django", Resource.ResourceType.LINK,
             "https://docs.djangoproject.com/fr/5.2/intro/tutorial01/", True),
            ("INF120", "SQL : sélection, filtres et tris",
             "Documentation SQLite — SELECT", Resource.ResourceType.LINK,
             "https://www.sqlite.org/lang_select.html", False),
        ]
        for order, (code, chapter_title, title, rtype, url, required) in enumerate(
            samples, start=1
        ):
            course = courses[code]
            Resource.objects.update_or_create(
                course=course, title=title,
                defaults={
                    "chapter": course.chapters.filter(title=chapter_title).first(),
                    "resource_type": rtype,
                    "url": url,
                    "order": order,
                    "is_required": required,
                    "is_visible": True,
                },
            )

        course = courses["INF101"]
        quiz, created = Quiz.objects.get_or_create(
            course=course, title="CC Python n°1",
            defaults={
                "description": "QCM sur les bases de Python (1A).",
                "chapter": course.chapters.filter(
                    title="Fonctions et modularité"
                ).first(),
                "duration_minutes": 20,
                "passing_score": 60,
                "is_published": True,
                "due_date": timezone.now() + timedelta(days=14),
            },
        )
        if created:
            questions = [
                ("Mot-clé pour définir une fonction ?",
                 [("function", False), ("def", True), ("fun", False)]),
                ("Quel type de collection est modifiable ?",
                 [("tuple", False), ("list", True), ("str", False)]),
                ("Que renvoie len([1, 2, 3]) ?",
                 [("2", False), ("3", True), ("6", False)]),
            ]
            for order, (text, choices) in enumerate(questions, start=1):
                q = Question.objects.create(quiz=quiz, text=text, points=1, order=order)
                for choice_text, ok in choices:
                    Choice.objects.create(question=q, text=choice_text, is_correct=ok)
