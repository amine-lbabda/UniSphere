from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils.text import slugify

from .programs import (
    PROGRAM_CHOICES,
    PROGRAM_FILIERE,
    PROGRAM_LABELS,
    PROGRAM_YEAR,
    filiere_label,
)


class UserProfile(models.Model):
    class Role(models.TextChoices):
        STUDENT = "student", "Étudiant"
        TEACHER = "teacher", "Enseignant"
        ADMIN = "admin", "Administrateur"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(
        "Rôle",
        max_length=20,
        choices=Role.choices,
        default=Role.STUDENT,
    )
    academic_level = models.CharField(
        "Parcours / spécialité",
        max_length=30,
        choices=PROGRAM_CHOICES,
        default="1A",
        blank=True,
        help_text="Choisi à la création du compte — détermine les modules affectés.",
    )
    student_id = models.CharField("Matricule", max_length=40, blank=True)
    phone = models.CharField("Téléphone", max_length=30, blank=True)
    photo = models.ImageField(
        "Photo de profil",
        upload_to="avatars/",
        blank=True,
        null=True,
    )

    class Meta:
        verbose_name = "Profil utilisateur"
        verbose_name_plural = "Profils utilisateurs"

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def photo_url(self):
        if self.photo:
            return self.photo.url
        return None

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_teacher(self):
        return self.role in (self.Role.TEACHER, self.Role.ADMIN) or self.user.is_superuser

    @property
    def filiere(self):
        return PROGRAM_FILIERE.get(self.academic_level, "")

    @property
    def filiere_display(self):
        return filiere_label(self.academic_level)

    @property
    def year(self):
        return PROGRAM_YEAR.get(self.academic_level)

    def get_academic_level_display(self):
        return PROGRAM_LABELS.get(self.academic_level, self.academic_level or "—")



class Category(models.Model):
    name = models.CharField("Nom", max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    color = models.CharField(max_length=7, default="#3b5bdb")

    class Meta:
        verbose_name = "Catégorie / département"
        verbose_name_plural = "Catégories"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class Course(models.Model):
    """Module universitaire (chaque enseignant est responsable de ses modules)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Brouillon"
        PUBLISHED = "published", "Publié"
        ARCHIVED = "archived", "Archivé"

    title = models.CharField("Titre du module", max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    code = models.CharField("Code module", max_length=20, unique=True)
    description = models.TextField("Description")
    short_description = models.CharField("Résumé", max_length=300, blank=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
        verbose_name="Département / filière",
    )
    instructor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="taught_courses",
        verbose_name="Enseignant responsable",
    )
    cover = models.ImageField(
        "Couverture",
        upload_to="covers/",
        blank=True,
        null=True,
    )
    status = models.CharField(
        "Statut",
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    level = models.CharField(
        "Parcours cible",
        max_length=30,
        choices=PROGRAM_CHOICES,
        default="1A",
        help_text="Les étudiants de ce parcours (ex. 1A, 3IA, 4A-FINTECH, 2EM, 1GC) reçoivent ce module.",
    )
    duration_hours = models.PositiveIntegerField("Volume horaire", default=21)
    prerequisites = models.TextField(
        "Prérequis",
        blank=True,
        help_text="Texte libre : ce que ce module exige (compétences, cours, outils…).",
    )
    required_courses = models.ManyToManyField(
        "self",
        symmetrical=False,
        blank=True,
        related_name="unlocks_courses",
        verbose_name="Modules prérequis",
        help_text="Modules structurés à réussir avant celui-ci.",
    )
    is_visible = models.BooleanField(
        "Visible pour les étudiants",
        default=True,
        help_text="Si désactivé, le module reste masqué même s’il est publié.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Module"
        verbose_name_plural = "Modules"
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.code} — {self.title}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)
            slug = base
            n = 1
            while Course.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{n}"
                n += 1
            self.slug = slug
        super().save(*args, **kwargs)
        # Keep resources in the course's class when the class changes.
        if self.pk:
            self.resources.exclude(target_level=self.level).update(
                target_level=self.level
            )

    def get_absolute_url(self):
        return reverse("courses:front_detail", kwargs={"slug": self.slug})

    @property
    def is_published(self):
        return self.status == self.Status.PUBLISHED

    @property
    def is_student_accessible(self):
        """Publié ET visible — règle côté étudiants."""
        return self.is_published and self.is_visible

    @property
    def visibility_label(self):
        if self.is_student_accessible:
            return "Visible"
        return "Masqué"

    @property
    def studio_state(self):
        """Publication/visibility state for Academic Studio UI (no extra DB field)."""
        if self.status == self.Status.ARCHIVED:
            return "archived"
        if self.status == self.Status.DRAFT:
            return "draft"
        if self.is_student_accessible:
            return "published"
        return "hidden"

    @property
    def studio_state_label(self):
        return {
            "draft": "Brouillon",
            "published": "Publié",
            "hidden": "Masqué",
            "archived": "Archivé",
        }.get(self.studio_state, self.get_status_display())

    @property
    def status_badge_class(self):
        return {
            self.Status.DRAFT: "badge-draft",
            self.Status.PUBLISHED: "badge-published",
            self.Status.ARCHIVED: "badge-archived",
        }.get(self.status, "")

    def readiness_score(self, res_count=None, quiz_count=None, student_count=None):
        """Content readiness 0–100 from available counts (not student progress)."""
        resources = (
            res_count
            if res_count is not None
            else getattr(self, "res_count", None)
        )
        quizzes = (
            quiz_count
            if quiz_count is not None
            else getattr(self, "quiz_count", None)
        )
        students = (
            student_count
            if student_count is not None
            else getattr(self, "student_count", None)
        )
        if resources is None:
            resources = self.resources.count()
        if quizzes is None:
            quizzes = self.quizzes.count()
        if students is None:
            students = self.enrollments.count()
        score = 10
        if self.status == self.Status.PUBLISHED:
            score += 25
        elif self.status == self.Status.DRAFT:
            score += 5
        if self.is_visible:
            score += 10
        score += min(int(resources), 5) * 8
        score += min(int(quizzes), 3) * 7
        if students:
            score += 10
        return max(0, min(100, score))

    def get_level_display(self):
        return PROGRAM_LABELS.get(self.level, self.level)

    @property
    def filiere(self):
        return PROGRAM_FILIERE.get(self.level, "")

    @property
    def filiere_display(self):
        return filiere_label(self.level)


class CourseChapter(models.Model):
    """Chapter / section inside a course (Academic Studio Course Builder)."""

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="chapters",
        verbose_name="Cours",
    )
    title = models.CharField("Titre du chapitre", max_length=200)
    order = models.PositiveIntegerField("Ordre", default=0)
    summary = models.TextField(
        "Résumé du chapitre",
        blank=True,
        help_text="Résumé pédagogique (générable depuis les ressources liées).",
    )
    summary_by_level = models.JSONField(
        "Résumés par niveau",
        default=dict,
        blank=True,
        help_text="Ex. {\"1A\": \"…\", \"2A\": \"…\"} — explications adaptées.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Chapitre"
        verbose_name_plural = "Chapitres"
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.course.code} · {self.title}"

    def summary_for_level(self, level_code):
        """Return level-adapted summary when available, else the base summary."""
        if level_code and isinstance(self.summary_by_level, dict):
            text = (self.summary_by_level.get(level_code) or "").strip()
            if text:
                return text
        return (self.summary or "").strip()


class Resource(models.Model):
    class ResourceType(models.TextChoices):
        PDF = "pdf", "PDF"
        VIDEO = "video", "Vidéo"
        LINK = "link", "Lien"
        DOCUMENT = "document", "Document"
        PRESENTATION = "presentation", "Présentation"
        EXERCISE = "exercise", "Exercice / TP"

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="resources",
        verbose_name="Module",
    )
    chapter = models.ForeignKey(
        "CourseChapter",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resources",
        verbose_name="Chapitre",
    )
    title = models.CharField("Titre", max_length=200)
    resource_type = models.CharField(
        "Type",
        max_length=20,
        choices=ResourceType.choices,
        default=ResourceType.DOCUMENT,
    )
    description = models.TextField("Description", blank=True)
    file = models.FileField(
        "Fichier",
        upload_to="resources/",
        blank=True,
        null=True,
    )
    url = models.URLField("URL", blank=True)
    target_level = models.CharField(
        "Niveau destiné",
        max_length=30,
        choices=PROGRAM_CHOICES,
        blank=True,
        help_text="Parcours étudiant destinataire (ex. 1A, 3IA, 1EM). Par défaut = parcours du module.",
    )
    order = models.PositiveIntegerField("Ordre", default=0)
    is_required = models.BooleanField("Obligatoire", default=False)
    is_visible = models.BooleanField(
        "Visible pour les étudiants",
        default=True,
        help_text="Une ressource masquée reste invisible même si le module est publié.",
    )
    scheduled_at = models.DateTimeField(
        "Publication programmée",
        null=True,
        blank=True,
        help_text="Si défini dans le futur, la ressource reste invisible jusqu’à cette date.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Ressource"
        verbose_name_plural = "Ressources"
        ordering = ["order", "created_at"]

    def __str__(self):
        return f"{self.title} ({self.get_resource_type_display()})"

    def save(self, *args, **kwargs):
        # Class → Course → Resource: target_level mirrors the course's class.
        if self.course_id:
            self.target_level = self.course.level
        super().save(*args, **kwargs)

    def get_target_level_display(self):
        return PROGRAM_LABELS.get(self.target_level, self.target_level or "—")

    @property
    def is_scheduled_future(self):
        from django.utils import timezone

        return bool(self.scheduled_at and self.scheduled_at > timezone.now())

    @property
    def is_available_to_students(self):
        """Server-side gate: visible flag + schedule window."""
        if not self.is_visible:
            return False
        if self.is_scheduled_future:
            return False
        return True

    @property
    def studio_state(self):
        if self.is_scheduled_future:
            return "scheduled"
        if self.is_visible:
            return "published"
        return "hidden"

    @property
    def studio_state_label(self):
        return {
            "published": "Publiée",
            "hidden": "Masquée",
            "scheduled": "Programmée",
        }.get(self.studio_state, self.visibility_label)

    @property
    def visibility_label(self):
        if self.is_scheduled_future:
            return "Programmée"
        return "Visible" if self.is_visible else "Masquée"


class Enrollment(models.Model):
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="enrollments",
        verbose_name="Étudiant",
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="enrollments",
        verbose_name="Module",
    )
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Inscription"
        verbose_name_plural = "Inscriptions"
        unique_together = ("student", "course")
        ordering = ["-enrolled_at"]

    def __str__(self):
        return f"{self.student} → {self.course.code}"


class ResourceView(models.Model):
    """
    Consultation d'une ressource par un étudiant (enregistrée quand il
    l'ouvre depuis UniSphere). Sert à la progression : « 3 documents sur 5 ».
    """

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="resource_views",
        verbose_name="Étudiant",
    )
    resource = models.ForeignKey(
        "Resource",
        on_delete=models.CASCADE,
        related_name="views",
        verbose_name="Ressource",
    )
    first_opened_at = models.DateTimeField("Première ouverture", auto_now_add=True)
    last_opened_at = models.DateTimeField("Dernière ouverture", auto_now=True)
    open_count = models.PositiveIntegerField("Ouvertures", default=1)

    class Meta:
        verbose_name = "Consultation de ressource"
        verbose_name_plural = "Consultations de ressources"
        unique_together = ("student", "resource")
        ordering = ["-last_opened_at"]

    def __str__(self):
        return f"{self.student} · {self.resource}"


class Quiz(models.Model):
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="quizzes",
        verbose_name="Module",
    )
    chapter = models.ForeignKey(
        CourseChapter,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="quizzes",
        verbose_name="Chapitre",
    )
    title = models.CharField("Titre", max_length=200)
    description = models.TextField("Description", blank=True)
    duration_minutes = models.PositiveIntegerField("Durée (min)", default=15)
    passing_score = models.PositiveIntegerField("Seuil de réussite (%)", default=60)
    is_published = models.BooleanField("Publié", default=False)
    is_practice = models.BooleanField(
        "Quiz d’entraînement",
        default=False,
        help_text="N’entre pas dans la note / progression officielle du module.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_quizzes",
        verbose_name="Créé par",
    )
    generation_source = models.CharField(
        "Source de génération",
        max_length=20,
        blank=True,
        default="",
        help_text="llm | heuristic | manual",
    )
    due_date = models.DateTimeField("Échéance", null=True, blank=True)
    order = models.PositiveIntegerField("Ordre", default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Quiz"
        verbose_name_plural = "Quiz"
        ordering = ["order", "-updated_at"]

    def __str__(self):
        return f"{self.title} ({self.course.code})"

    @property
    def question_count(self):
        return self.questions.count()


class Question(models.Model):
    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name="questions",
        verbose_name="Quiz",
    )
    text = models.TextField("Énoncé")
    points = models.PositiveIntegerField("Points", default=1)
    order = models.PositiveIntegerField("Ordre", default=0)

    class Meta:
        verbose_name = "Question"
        verbose_name_plural = "Questions"
        ordering = ["order", "id"]

    def __str__(self):
        return self.text[:60]


class Choice(models.Model):
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="choices",
        verbose_name="Question",
    )
    text = models.CharField("Réponse", max_length=400)
    is_correct = models.BooleanField("Correcte", default=False)

    class Meta:
        verbose_name = "Choix"
        verbose_name_plural = "Choix"

    def __str__(self):
        return self.text[:60]


class QuizAttempt(models.Model):
    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name="attempts",
        verbose_name="Quiz",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_attempts",
        verbose_name="Étudiant",
    )
    score = models.FloatField("Score (%)", default=0)
    passed = models.BooleanField("Réussi", default=False)
    answers = models.JSONField("Réponses", default=dict, blank=True)
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Tentative de quiz"
        verbose_name_plural = "Tentatives de quiz"
        ordering = ["-completed_at"]

    def __str__(self):
        return f"{self.student} — {self.quiz.title} ({self.score}%)"


class ExerciseSeries(models.Model):
    """Série d’exercices liée à un chapitre (devoir à rendre)."""

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="exercise_series",
        verbose_name="Module",
    )
    chapter = models.ForeignKey(
        CourseChapter,
        on_delete=models.CASCADE,
        related_name="exercise_series",
        verbose_name="Chapitre",
    )
    title = models.CharField("Titre", max_length=200)
    instructions = models.TextField(
        "Consignes générales",
        blank=True,
        help_text="Consignes pour toute la série (format de rendu, critères, etc.).",
    )
    max_score = models.PositiveIntegerField("Note maximale", default=20)
    is_published = models.BooleanField("Publiée aux étudiants", default=False)
    generated_by_ai = models.BooleanField("Générée par IA", default=False)
    generation_source = models.CharField(
        "Source",
        max_length=20,
        blank=True,
        default="",
    )
    due_date = models.DateTimeField("Échéance", null=True, blank=True)
    order = models.PositiveIntegerField("Ordre", default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_exercise_series",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Série d’exercices"
        verbose_name_plural = "Séries d’exercices"
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.course.code} · {self.title}"


class ExerciseItem(models.Model):
    series = models.ForeignKey(
        ExerciseSeries,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Série",
    )
    title = models.CharField("Titre", max_length=200)
    prompt = models.TextField("Énoncé")
    hints = models.TextField("Indices / conseils", blank=True)
    max_points = models.PositiveIntegerField("Points", default=5)
    order = models.PositiveIntegerField("Ordre", default=0)

    class Meta:
        verbose_name = "Exercice"
        verbose_name_plural = "Exercices"
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class ExerciseSubmission(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Brouillon"
        SUBMITTED = "submitted", "Soumis"
        GRADED = "graded", "Corrigé"
        RETURNED = "returned", "À retravailler"

    series = models.ForeignKey(
        ExerciseSeries,
        on_delete=models.CASCADE,
        related_name="submissions",
        verbose_name="Série",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="exercise_submissions",
        verbose_name="Étudiant",
    )
    text_answer = models.TextField("Réponse écrite", blank=True)
    status = models.CharField(
        "Statut",
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    score = models.FloatField("Note", null=True, blank=True)
    teacher_feedback = models.TextField("Remarques de l’enseignant", blank=True)
    submitted_at = models.DateTimeField("Soumis le", null=True, blank=True)
    graded_at = models.DateTimeField("Corrigé le", null=True, blank=True)
    graded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="graded_exercise_submissions",
        verbose_name="Corrigé par",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Rendu d’exercices"
        verbose_name_plural = "Rendus d’exercices"
        ordering = ["-updated_at"]
        unique_together = [("series", "student")]

    def __str__(self):
        return f"{self.student} → {self.series.title} ({self.get_status_display()})"


class ExerciseSubmissionFile(models.Model):
    submission = models.ForeignKey(
        ExerciseSubmission,
        on_delete=models.CASCADE,
        related_name="files",
        verbose_name="Rendu",
    )
    file = models.FileField("Fichier", upload_to="exercise_submissions/%Y/%m/")
    original_name = models.CharField("Nom original", max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Fichier de rendu"
        verbose_name_plural = "Fichiers de rendu"
        ordering = ["uploaded_at"]

    def __str__(self):
        return self.original_name or self.file.name


class Certificate(models.Model):
    """Attestation de réussite générée automatiquement à la fin d’un module."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="certificates",
        verbose_name="Étudiant",
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="certificates",
        verbose_name="Module",
    )
    code = models.CharField("Code de vérification", max_length=32, unique=True)
    score_average = models.FloatField("Score moyen (%)", default=0)
    progress_percent = models.PositiveIntegerField("Progression (%)", default=100)
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Certificat"
        verbose_name_plural = "Certificats"
        ordering = ["-issued_at"]
        unique_together = [("student", "course")]

    def __str__(self):
        return f"{self.course.code} · {self.student} · {self.code}"

    def get_absolute_url(self):
        return reverse("courses:student_certificate_detail", kwargs={"pk": self.pk})


def infer_notification_kind(title="", level="", link=""):
    """
    Déduit le type d'une note à partir des préfixes de titre utilisés par
    UniSphere (« Nouveau quiz — », « Certificat — »…). Sert au rétro-remplissage
    et de filet de sécurité quand un appelant ne précise pas `kind`.
    """
    t = (title or "").strip().lower()
    rules = [
        (("certificat",), "milestone"),
        (("résultat quiz", "correction"), "result"),
        (("rappel", "échéance"), "deadline"),
        (("nouveau quiz", "quiz publié"), "quiz"),
        (("nouvelle ressource",), "resource"),
        (("rendu reçu", "série"), "exercise"),
        (("nouveau module", "module affecté"), "module"),
        (("bienvenue",), "announcement"),
        (("nouveau message",), "message"),
    ]
    for prefixes, kind in rules:
        if t.startswith(prefixes):
            return kind
    if level == "deadline" and "/quiz/" in (link or ""):
        return "deadline"
    return "info"


class Notification(models.Model):
    class Level(models.TextChoices):
        INFO = "info", "Info"
        SUCCESS = "success", "Succès"
        WARNING = "warning", "Alerte"
        DEADLINE = "deadline", "Échéance"

    class Kind(models.TextChoices):
        MODULE = "module", "Module"
        RESOURCE = "resource", "Ressource"
        QUIZ = "quiz", "Quiz"
        EXERCISE = "exercise", "Exercice"
        DEADLINE = "deadline", "Échéance"
        RESULT = "result", "Résultat"
        MILESTONE = "milestone", "Jalon"
        ANNOUNCEMENT = "announcement", "Annonce"
        MESSAGE = "message", "Message"
        INFO = "info", "Information"

    kind = models.CharField(
        "Type",
        max_length=20,
        choices=Kind.choices,
        blank=True,
        help_text="Type de note académique (déduit du titre si vide).",
    )

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        verbose_name="Destinataire",
    )
    title = models.CharField("Titre", max_length=200)
    message = models.TextField("Message")
    level = models.CharField(
        max_length=20,
        choices=Level.choices,
        default=Level.INFO,
    )
    link = models.CharField("Lien", max_length=300, blank=True)
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    is_read = models.BooleanField("Lu", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Notification"
        verbose_name_plural = "Notifications"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.kind:
            self.kind = infer_notification_kind(self.title, self.level, self.link)
        super().save(*args, **kwargs)


class TeacherProgramAssignment(models.Model):
    """Admin assigns academic programmes (classes) to a teacher."""

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="program_assignments",
        verbose_name="Enseignant",
    )
    program_code = models.CharField(
        "Classe / parcours",
        max_length=30,
        choices=PROGRAM_CHOICES,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Affectation enseignant–classe"
        verbose_name_plural = "Affectations enseignant–classe"
        unique_together = ("teacher", "program_code")
        ordering = ["program_code"]

    def __str__(self):
        return f"{self.teacher} → {self.program_code}"

    @property
    def program_label(self):
        return PROGRAM_LABELS.get(self.program_code, self.program_code)


class Conversation(models.Model):
    """Fil de messages privé entre un étudiant et l’un de ses enseignants."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="student_conversations", verbose_name="Étudiant",
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="teacher_conversations", verbose_name="Enseignant",
    )
    student_last_read = models.DateTimeField("Lu par l’étudiant", null=True, blank=True)
    teacher_last_read = models.DateTimeField("Lu par l’enseignant", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField("Dernier message", null=True, blank=True, db_index=True)

    class Meta:
        verbose_name = "Conversation"
        verbose_name_plural = "Conversations"
        constraints = [
            models.UniqueConstraint(fields=["student", "teacher"], name="unique_student_teacher_conversation"),
        ]
        ordering = ["-last_message_at", "-created_at"]

    def __str__(self):
        return f"{self.student} ↔ {self.teacher}"

    def other(self, user):
        return self.teacher if user.pk == self.student_id else self.student

    def last_read_for(self, user):
        return self.student_last_read if user.pk == self.student_id else self.teacher_last_read

    def mark_read(self, user, when):
        field = "student_last_read" if user.pk == self.student_id else "teacher_last_read"
        setattr(self, field, when)
        Conversation.objects.filter(pk=self.pk).update(**{field: when})


def message_upload_to(instance, filename):
    return f"messages/{instance.conversation_id}/{filename}"


class Message(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "Texte"
        FILE = "file", "Fichier"
        IMAGE = "image", "Image"
        VOICE = "voice", "Message vocal"

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages", verbose_name="Conversation",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="sent_messages", verbose_name="Auteur",
    )
    kind = models.CharField("Type", max_length=10, choices=Kind.choices, default=Kind.TEXT)
    body = models.TextField("Message", blank=True)
    attachment = models.FileField("Pièce jointe", upload_to=message_upload_to, blank=True)
    attachment_name = models.CharField("Nom du fichier", max_length=255, blank=True)
    attachment_size = models.PositiveIntegerField("Taille (octets)", default=0)
    duration_seconds = models.PositiveIntegerField("Durée (vocal)", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Message"
        verbose_name_plural = "Messages"
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.sender} · {self.get_kind_display()} · {self.created_at:%d/%m %H:%M}"

    @property
    def extension(self):
        name = self.attachment_name or ""
        return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def teacher_assigned_program_codes(user):
    """
    Programmes (classes) assigned to this teacher by admin.

    TeacherProgramAssignment is the single source of truth: removing every
    assignment really revokes access (legacy data is backfilled by
    migration 0013, not derived from Course.level at runtime).
    """
    if not user or not user.is_authenticated:
        return []
    return list(
        TeacherProgramAssignment.objects.filter(teacher=user)
        .order_by("program_code")
        .values_list("program_code", flat=True)
    )


def teacher_can_teach_program(user, program_code):
    if not program_code:
        return False
    return program_code in teacher_assigned_program_codes(user)


def sync_program_enrollments(course, *, notify=False, notify_callback=None):
    """
    Règle métier : un module accessible (publié + visible) pour un parcours
    est affecté à TOUS les étudiants de ce parcours (ex. tous les 1A).
    Returns newly enrolled User instances.
    """
    if not course or not course.level or not course.is_student_accessible:
        return []
    students = UserProfile.objects.filter(
        role=UserProfile.Role.STUDENT,
        academic_level=course.level,
    ).select_related("user")
    newly = []
    for sp in students:
        _, was_created = Enrollment.objects.get_or_create(
            student=sp.user, course=course
        )
        if was_created:
            newly.append(sp.user)
            if notify and notify_callback:
                notify_callback(sp.user, course)
    return newly


def make_course_available_to_program(course, *, notify=False, notify_callback=None):
    """
    Si le module est marqué visible pour un parcours : le publie si besoin,
    puis inscrit tous les élèves de cette classe.
    """
    if not course or not course.level:
        return []
    if course.is_visible and course.status != Course.Status.PUBLISHED:
        course.status = Course.Status.PUBLISHED
        if not course.published_at:
            from django.utils import timezone

            course.published_at = timezone.now()
        course.save(update_fields=["status", "published_at", "updated_at"])
    return sync_program_enrollments(
        course, notify=notify, notify_callback=notify_callback
    )


def assign_modules_for_student(user):
    """Affecte automatiquement les modules publiés correspondant au parcours de l'étudiant."""
    try:
        profile = UserProfile.objects.get(user=user)
    except UserProfile.DoesNotExist:
        return []
    if not profile.is_student or not profile.academic_level:
        return []
    courses = Course.objects.filter(
        status=Course.Status.PUBLISHED,
        is_visible=True,
        level=profile.academic_level,
    )
    created = []
    for course in courses:
        _, was_created = Enrollment.objects.get_or_create(student=user, course=course)
        if was_created:
            created.append(course)
    return created


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance)
