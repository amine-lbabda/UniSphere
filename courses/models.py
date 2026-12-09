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
    skills = models.CharField(
        "Compétences déclarées",
        max_length=500,
        blank=True,
        help_text="Séparées par des virgules (ex. Python, SQL, Réseaux).",
    )
    interests = models.CharField(
        "Centres d’intérêt",
        max_length=500,
        blank=True,
        help_text="Séparés par des virgules (ex. IA, Web, Finance).",
    )
    bio = models.TextField("Bio", blank=True, max_length=600)
    onboarding_done = models.BooleanField("Guide de démarrage terminé", default=False)
    class Gender(models.TextChoices):
        MALE = "M", "Masculin"
        FEMALE = "F", "Féminin"

    gender = models.CharField("Sexe", max_length=1, choices=Gender.choices, blank=True)
    # ─── Profil professionnel (enseignants) ───
    class Department(models.TextChoices):
        INFORMATIQUE = "info", "Informatique"
        TELECOM = "telecom", "Télécommunications"
        GENIE_CIVIL = "gc", "Génie civil"
        ELECTROMECANIQUE = "em", "Électromécanique"
        BUSINESS = "business", "Business & finance"
        MATHS = "maths", "Mathématiques"
        LANGUES = "langues", "Langues & communication"

    class Grade(models.TextChoices):
        VACATAIRE = "vacataire", "Enseignant vacataire"
        ASSISTANT = "assistant", "Assistant"
        MAITRE_ASSISTANT = "ma", "Maître assistant"
        MAITRE_CONF = "mc", "Maître de conférences"
        PROFESSEUR = "pr", "Professeur"

    department = models.CharField("Département", max_length=20, choices=Department.choices, blank=True)
    grade = models.CharField("Grade", max_length=20, choices=Grade.choices, blank=True)
    specialties = models.CharField("Spécialités", max_length=300, blank=True)
    office = models.CharField("Bureau", max_length=60, blank=True)
    office_hours = models.CharField("Heures de permanence", max_length=200, blank=True)
    email_verified = models.BooleanField(
        "Email vérifié",
        default=True,
        help_text="Faux tant que l’étudiant inscrit n’a pas cliqué sur le lien reçu par email.",
    )
    face_descriptor = models.JSONField(
        "Signature faciale",
        null=True,
        blank=True,
        help_text="Vecteur de 128 valeurs calculé dans le navigateur (aucune photo stockée).",
    )
    face_enabled_at = models.DateTimeField("Connexion faciale activée le", null=True, blank=True)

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

    @staticmethod
    def _split_tags(value):
        seen = []
        for raw in (value or "").split(","):
            tag = raw.strip()
            if tag and tag.lower() not in [t.lower() for t in seen]:
                seen.append(tag)
        return seen

    @property
    def face_login_enabled(self):
        return bool(self.face_descriptor)

    @property
    def can_use_face_login(self):
        """Connexion par caméra réservée aux étudiants et enseignants."""
        return self.role in (self.Role.STUDENT, self.Role.TEACHER)

    @property
    def specialty_list(self):
        return self._split_tags(self.specialties)

    @property
    def skill_list(self):
        return self._split_tags(self.skills)

    @property
    def interest_list(self):
        return self._split_tags(self.interests)


class LoginHistory(models.Model):
    """Historique des connexions (réussies, échouées, déconnexions)."""

    class Event(models.TextChoices):
        LOGIN = "login", "Connexion"
        FAILED = "failed", "Échec de connexion"
        LOGOUT = "logout", "Déconnexion"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="login_history",
        verbose_name="Utilisateur",
    )
    username = models.CharField("Identifiant saisi", max_length=150, blank=True)
    event = models.CharField(
        "Événement", max_length=10, choices=Event.choices, default=Event.LOGIN
    )
    ip_address = models.GenericIPAddressField("Adresse IP", null=True, blank=True)
    user_agent = models.CharField("Navigateur", max_length=300, blank=True)
    created_at = models.DateTimeField("Date", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Historique de connexion"
        verbose_name_plural = "Historique des connexions"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.username or self.user} — {self.get_event_display()}"

    @property
    def browser_label(self):
        ua = (self.user_agent or "").lower()
        for key, label in (
            ("edg", "Edge"),
            ("opr", "Opera"),
            ("chrome", "Chrome"),
            ("firefox", "Firefox"),
            ("safari", "Safari"),
        ):
            if key in ua:
                return label
        return "Autre" if ua else "—"


class UserActivity(models.Model):
    """Suivi de l'activité utilisateur (pages consultées / actions)."""

    class Kind(models.TextChoices):
        VIEW = "view", "Consultation"
        ACTION = "action", "Action"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="activities",
        verbose_name="Utilisateur",
    )
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.VIEW)
    path = models.CharField("Chemin", max_length=300)
    view_name = models.CharField("Vue", max_length=120, blank=True)
    label = models.CharField("Libellé", max_length=200, blank=True)
    method = models.CharField(max_length=8, default="GET")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Activité utilisateur"
        verbose_name_plural = "Activités utilisateurs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} · {self.label or self.path}"


class RolePermission(models.Model):
    """Permission accordée (ou non) à un rôle — gérée depuis la console admin."""

    role = models.CharField(max_length=20, choices=UserProfile.Role.choices)
    codename = models.CharField(max_length=60)
    allowed = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Permission de rôle"
        verbose_name_plural = "Permissions des rôles"
        unique_together = ("role", "codename")

    def __str__(self):
        return f"{self.role}:{self.codename}={'oui' if self.allowed else 'non'}"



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


class PendingRegistration(models.Model):
    """
    Inscription étudiant en attente de confirmation par email.
    Le compte (User) n'est créé qu'au clic sur le lien reçu : une adresse
    ESPRIT inexistante ne reçoit jamais le lien, donc aucun compte n'est créé.
    """

    email = models.EmailField("Email ESPRIT", unique=True)
    username = models.CharField("Identifiant", max_length=150)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    password_hash = models.CharField(max_length=256)
    gender = models.CharField(max_length=1, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    academic_level = models.CharField(max_length=30)
    face_descriptor = models.JSONField(null=True, blank=True)
    photo = models.ImageField(upload_to="avatars/", blank=True, null=True)
    token_hash = models.CharField(max_length=64, unique=True)
    # Empreintes des liens envoyés précédemment (double clic sur « Créer mon
    # compte », nouvelle inscription ou « Renvoyer l'email ») : ils restent
    # valables tant que l'inscription est en attente.
    previous_token_hashes = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    MAX_PREVIOUS_TOKENS = 5

    class Meta:
        verbose_name = "Inscription en attente"
        verbose_name_plural = "Inscriptions en attente"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.username} <{self.email}> (en attente)"

    @staticmethod
    def hash_token(token):
        import hashlib

        return hashlib.sha256(token.encode()).hexdigest()

    @classmethod
    def expiry_cutoff(cls):
        from datetime import timedelta

        from django.utils import timezone

        return timezone.now() - timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT)

    @property
    def is_expired(self):
        return self.created_at < self.expiry_cutoff()

    def known_token_hashes(self):
        """Empreinte actuelle + celles des derniers liens envoyés (les plus récents d'abord)."""
        return ([self.token_hash] + list(self.previous_token_hashes or []))[
            : self.MAX_PREVIOUS_TOKENS
        ]

    @classmethod
    def find_by_token(cls, token):
        """Inscription en attente (non expirée) correspondant au lien, récent ou plus ancien."""
        digest = cls.hash_token(token or "")
        active = cls.active()
        pending = active.filter(token_hash=digest).first()
        if pending is None:
            pending = next(
                (p for p in active if digest in (p.previous_token_hashes or [])), None
            )
        return pending

    @classmethod
    def active(cls):
        return cls.objects.filter(created_at__gte=cls.expiry_cutoff())

    @classmethod
    def purge_expired(cls):
        for p in cls.objects.filter(created_at__lt=cls.expiry_cutoff()):
            p.delete_with_photo()

    def delete_with_photo(self):
        if self.photo:
            self.photo.delete(save=False)
        self.delete()


# ─── Espace binôme (matching entre étudiants) ─────────────


class StudyPair(models.Model):
    """Binôme formé via le matching : espace de travail partagé entre 2 étudiants."""

    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        ACCEPTED = "accepted", "Actif"
        DECLINED = "declined", "Refusé"
        ENDED = "ended", "Terminé"

    inviter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="pairs_sent", verbose_name="Invité par",
    )
    invitee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="pairs_received", verbose_name="Invité",
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    message = models.CharField("Message d'invitation", max_length=300, blank=True)
    meet_link = models.URLField("Lien Google Meet", blank=True)
    notes = models.TextField("Notes partagées", blank=True)
    notes_updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+",
    )
    notes_updated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    # ─── Minuteur partagé (Pomodoro synchronisé entre les deux membres) ───
    # En cours : timer_ends_at renseigné. En pause : timer_left renseigné.
    # À l'arrêt : les deux vides (durée complète du mode choisi).
    timer_minutes = models.PositiveSmallIntegerField("Minuteur (min)", default=25)
    timer_ends_at = models.DateTimeField(null=True, blank=True)
    timer_left = models.PositiveIntegerField(null=True, blank=True)
    timer_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+",
    )
    timer_updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Binôme"
        verbose_name_plural = "Binômes"

    def __str__(self):
        return f"{self.inviter} + {self.invitee} ({self.get_status_display()})"

    @classmethod
    def between(cls, a, b):
        """Binôme en cours (en attente ou actif) entre deux étudiants, s'il existe."""
        return (
            cls.objects.filter(
                models.Q(inviter=a, invitee=b) | models.Q(inviter=b, invitee=a),
                status__in=[cls.Status.PENDING, cls.Status.ACCEPTED],
            )
            .order_by("-created_at")
            .first()
        )

    @classmethod
    def for_user(cls, user):
        return cls.objects.filter(models.Q(inviter=user) | models.Q(invitee=user))

    def members(self):
        return [self.inviter, self.invitee]

    def has_member(self, user):
        return user.pk in (self.inviter_id, self.invitee_id)

    def partner_of(self, user):
        return self.invitee if user.pk == self.inviter_id else self.inviter

    @property
    def is_active(self):
        return self.status == self.Status.ACCEPTED


class PairMessage(models.Model):
    pair = models.ForeignKey(StudyPair, on_delete=models.CASCADE, related_name="chat")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class PairTask(models.Model):
    class Priority(models.IntegerChoices):
        HIGH = 1, "Haute"
        NORMAL = 2, "Normale"
        LOW = 3, "Basse"

    # Poids utilisés pour répartir équitablement la charge de travail.
    WEIGHTS = {Priority.HIGH: 3, Priority.NORMAL: 2, Priority.LOW: 1}

    pair = models.ForeignKey(StudyPair, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField("Tâche", max_length=200)
    priority = models.PositiveSmallIntegerField(
        "Priorité", choices=Priority.choices, default=Priority.NORMAL
    )
    reminder_sent = models.BooleanField("Rappel envoyé", default=False)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+", verbose_name="Assignée à",
    )
    due_date = models.DateField("Échéance", null=True, blank=True)
    done = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["done", "priority", "due_date", "created_at"]

    @property
    def weight(self):
        return self.WEIGHTS.get(self.priority, 2)


class PairSession(models.Model):
    """Séance de travail planifiée (avec le lien Meet du binôme)."""

    pair = models.ForeignKey(StudyPair, on_delete=models.CASCADE, related_name="sessions")
    title = models.CharField("Objet", max_length=150)
    starts_at = models.DateTimeField("Date et heure")
    duration_minutes = models.PositiveSmallIntegerField("Durée (min)", default=60)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]


class PairLink(models.Model):
    """Ressource partagée (lien vers un document, une vidéo, un dépôt…)."""

    pair = models.ForeignKey(StudyPair, on_delete=models.CASCADE, related_name="links")
    title = models.CharField("Titre", max_length=150)
    url = models.URLField("Lien")
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


# ─── Paramètres personnels ────────────────────────────────


class UserPreferences(models.Model):
    """Paramètres de l'utilisateur (apparence, confidentialité, binômes)."""

    class Theme(models.TextChoices):
        LIGHT = "light", "Clair"
        STUDY = "study", "Mode étude (sombre)"
        AUTO = "auto", "Automatique (sombre de 19 h à 7 h)"

    class Accent(models.TextChoices):
        INDIGO = "indigo", "Indigo"
        TEAL = "teal", "Lagon"
        ROSE = "rose", "Framboise"
        AMBER = "amber", "Soleil"
        EMERALD = "emerald", "Émeraude"

    class TextSize(models.TextChoices):
        SMALL = "s", "Compact"
        MEDIUM = "m", "Standard"
        LARGE = "l", "Grand"

    DAYS = [("mon", "Lun"), ("tue", "Mar"), ("wed", "Mer"), ("thu", "Jeu"),
            ("fri", "Ven"), ("sat", "Sam"), ("sun", "Dim")]
    SLOTS = [("am", "Matin"), ("pm", "Après-midi"), ("ev", "Soir")]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferences"
    )
    theme = models.CharField(max_length=10, choices=Theme.choices, default=Theme.LIGHT)
    accent = models.CharField(max_length=10, choices=Accent.choices, default=Accent.INDIGO)
    text_size = models.CharField(max_length=1, choices=TextSize.choices, default=TextSize.MEDIUM)
    reduce_motion = models.BooleanField("Réduire les animations", default=False)

    matching_visible = models.BooleanField("Apparaître dans le matching", default=True)
    accept_pair_invites = models.BooleanField("Accepter les invitations de binôme", default=True)
    show_presence = models.BooleanField("Montrer quand je suis dans l’espace binôme", default=True)
    notify_pair_activity = models.BooleanField("Notifications d’activité du binôme", default=True)
    availability = models.JSONField("Disponibilités", default=list, blank=True)

    # Accessibilité
    dyslexia_font = models.BooleanField("Police adaptée à la dyslexie", default=False)
    high_contrast = models.BooleanField("Contraste élevé", default=False)
    tts_enabled = models.BooleanField("Lecture vocale des pages", default=True)

    # Mode absence
    class AbsenceReason(models.TextChoices):
        INTERNSHIP = "stage", "Stage"
        SICK = "maladie", "Maladie"
        TRAVEL = "deplacement", "Déplacement"
        LEAVE = "conge", "Congé"
        MISSION = "mission", "Mission / conférence"
        TRAINING = "formation", "Formation"
        OTHER = "autre", "Autre"

    STUDENT_REASONS = ("stage", "maladie", "deplacement", "autre")
    TEACHER_REASONS = ("conge", "mission", "formation", "maladie", "autre")

    absence_reason = models.CharField(max_length=12, choices=AbsenceReason.choices, blank=True)
    absence_until = models.DateField("Absent(e) jusqu’au", null=True, blank=True)
    absence_message = models.CharField("Message d’absence", max_length=200, blank=True)

    # ─── Préférences d'enseignement ───
    sign_with_office_hours = models.BooleanField(
        "Ajouter mes permanences et mon bureau à mes messages", default=True
    )
    message_signature = models.CharField("Signature des messages", max_length=120, blank=True)
    attendance_autoclose_hours = models.PositiveSmallIntegerField(
        "Clôture automatique des séances (heures)", default=4
    )
    announcement_default_level = models.CharField(
        "Importance par défaut des annonces", max_length=10, default="info"
    )
    AUTOCLOSE_CHOICES = (2, 4, 8, 12)

    # ─── Préférences d'administration ───
    admin_users_per_page = models.PositiveSmallIntegerField(
        "Utilisateurs par page dans la console", default=12
    )
    admin_invite_by_default = models.BooleanField(
        "Cocher « Envoyer une invitation » à la création d'un compte", default=True
    )
    admin_notify_lockouts = models.BooleanField(
        "Me notifier des comptes verrouillés", default=True
    )
    PER_PAGE_CHOICES = (12, 25, 50, 100)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Paramètres utilisateur"
        verbose_name_plural = "Paramètres utilisateurs"

    def __str__(self):
        return f"Paramètres de {self.user}"

    @classmethod
    def for_user(cls, user):
        prefs, _ = cls.objects.get_or_create(user=user)
        return prefs

    @property
    def absence_active(self):
        from django.utils import timezone

        return bool(self.absence_until and self.absence_until >= timezone.localdate())

    @classmethod
    def absent_user_ids(cls):
        from django.utils import timezone

        return set(
            cls.objects.filter(absence_until__gte=timezone.localdate()).values_list("user_id", flat=True)
        )

    @classmethod
    def valid_slots(cls):
        return {f"{d}-{s}" for d, _ in cls.DAYS for s, _ in cls.SLOTS}

    @classmethod
    def slot_label(cls, code):
        day, _, slot = code.partition("-")
        return f"{dict(cls.DAYS).get(day, day)} {dict(cls.SLOTS).get(slot, slot).lower()}"


# ─── Sécurité avancée ─────────────────────────────────────


class LoginAlert(models.Model):
    """Connexion jugée inhabituelle : un email « Est-ce bien vous ? » est envoyé."""

    class Status(models.TextChoices):
        PENDING = "pending", "À vérifier"
        CONFIRMED = "confirmed", "C’était moi"
        BLOCKED = "blocked", "Bloquée"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="login_alerts"
    )
    token_hash = models.CharField(max_length=64, unique=True)
    reasons = models.JSONField(default=list)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    session_key = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Alerte de connexion"
        verbose_name_plural = "Alertes de connexion"


# ─── Espace enseignant : suivi, présence, annonces ───────


class StudentFollowUp(models.Model):
    """Statut de suivi d'un étudiant par un enseignant (privé à l'enseignant)."""

    class Status(models.TextChoices):
        TO_CONTACT = "to_contact", "À contacter"
        IN_PROGRESS = "in_progress", "En suivi"
        RESOLVED = "resolved", "Résolu"

    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="followups_given")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="followups_received")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TO_CONTACT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Suivi d’étudiant"
        verbose_name_plural = "Suivis d’étudiants"
        constraints = [models.UniqueConstraint(fields=["teacher", "student"], name="uniq_followup")]

    def __str__(self):
        return f"{self.student} suivi par {self.teacher} ({self.get_status_display()})"


class FollowUpNote(models.Model):
    """Note privée ou trace d'un message envoyé, dans le journal de suivi."""

    class Kind(models.TextChoices):
        NOTE = "note", "Note privée"
        MESSAGE = "message", "Message envoyé"
        STATUS = "status", "Changement de statut"

    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.NOTE)
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Note de suivi"
        verbose_name_plural = "Notes de suivi"


class AttendanceSession(models.Model):
    """Séance (examen, TP, cours…) dont la présence est relevée par la carte étudiant."""

    class Kind(models.TextChoices):
        EXAM = "exam", "Examen"
        TP = "tp", "TP"
        COURSE = "course", "Cours"
        OTHER = "other", "Autre"

    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attendance_sessions")
    title = models.CharField("Intitulé", max_length=150)
    kind = models.CharField("Type", max_length=10, choices=Kind.choices, default=Kind.COURSE)
    room = models.CharField("Salle", max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Séance (présence)"
        verbose_name_plural = "Séances (présence)"

    def __str__(self):
        return self.title

    @staticmethod
    def _autoclose_hours(teacher_id):
        hours = UserPreferences.objects.filter(user_id=teacher_id).values_list(
            "attendance_autoclose_hours", flat=True
        ).first()
        return hours or 4

    @property
    def is_open(self):
        """Ouverte si non clôturée et pas encore dépassée la durée choisie dans les Paramètres."""
        from datetime import timedelta

        from django.utils import timezone

        if self.closed_at is not None:
            return False
        return timezone.now() - self.created_at < timedelta(hours=self._autoclose_hours(self.teacher_id))

    @property
    def auto_closed(self):
        return self.closed_at is None and not self.is_open

    @classmethod
    def open_for(cls, teacher):
        """Séance ouverte la plus récente : les cartes vérifiées y sont ajoutées."""
        from datetime import timedelta

        from django.utils import timezone

        return cls.objects.filter(
            teacher=teacher, closed_at__isnull=True,
            created_at__gte=timezone.now() - timedelta(hours=cls._autoclose_hours(teacher.pk)),
        ).first()


class AttendanceRecord(models.Model):
    class Method(models.TextChoices):
        CARD = "card", "Carte étudiant"
        MANUAL = "manual", "Ajout manuel"

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name="records")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attendance_records")
    method = models.CharField(max_length=10, choices=Method.choices, default=Method.CARD)
    checked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["checked_at"]
        constraints = [models.UniqueConstraint(fields=["session", "student"], name="uniq_attendance")]


class Announcement(models.Model):
    """Annonce envoyée par un enseignant à un groupe de ses étudiants (historique)."""

    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="announcements_sent")
    title = models.CharField("Titre", max_length=150)
    message = models.TextField("Message", max_length=1500)
    audience = models.CharField("Destinataires", max_length=150)
    recipients_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Annonce"
        verbose_name_plural = "Annonces"


# ─── Administration : audit, sécurité, groupes, données personnelles ───


class AuditLog(models.Model):
    """Journal d'audit — jamais modifié ni supprimé depuis l'application."""

    class Action(models.TextChoices):
        USER_CREATE = "user_create", "Création de compte"
        USER_UPDATE = "user_update", "Modification de compte"
        USER_DELETE = "user_delete", "Suppression de compte"
        USER_ACTIVATE = "user_activate", "Activation de compte"
        USER_DEACTIVATE = "user_deactivate", "Désactivation de compte"
        ROLE_CHANGE = "role_change", "Changement de rôle"
        INVITE = "invite", "Invitation envoyée"
        IMPORT = "import", "Import en masse"
        BULK = "bulk", "Action groupée"
        EXPORT = "export", "Export de données"
        PERMISSIONS = "permissions", "Modification des permissions"
        UNLOCK = "unlock", "Déverrouillage de compte"
        LOCK = "lock", "Verrouillage automatique"
        IMPERSONATE_START = "imp_start", "Début « Se connecter en tant que »"
        IMPERSONATE_STOP = "imp_stop", "Fin « Se connecter en tant que »"
        GROUP = "group", "Groupe / classe"
        ABSENCE = "absence", "Absence"
        ANONYMIZE = "anonymize", "Anonymisation"
        DELETION_REQUEST = "deletion", "Demande de suppression"
        REMINDER = "reminder", "Rappel envoyé"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    actor_label = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=20, choices=Action.choices)
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    target_label = models.CharField(max_length=200, blank=True)
    summary = models.CharField(max_length=300)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Entrée du journal d’audit"
        verbose_name_plural = "Journal d’audit"

    def __str__(self):
        return f"{self.created_at:%d/%m/%Y %H:%M} — {self.summary}"


class AccountLock(models.Model):
    """Verrouillage temporaire après trop de mots de passe incorrects."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lock")
    failures = models.PositiveIntegerField(default=0)
    locked_at = models.DateTimeField(auto_now_add=True)
    locked_until = models.DateTimeField()
    last_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        verbose_name = "Compte verrouillé"
        verbose_name_plural = "Comptes verrouillés"

    @property
    def active(self):
        from django.utils import timezone

        return self.locked_until > timezone.now()


class StudentGroup(models.Model):
    """Groupe / classe (ex. 3IA-1) : des étudiants et leurs enseignants référents."""

    name = models.CharField("Nom du groupe", max_length=40)
    program = models.CharField("Parcours", max_length=20, choices=PROGRAM_CHOICES)
    academic_year = models.CharField("Année universitaire", max_length=9)
    students = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="student_groups", blank=True)
    teachers = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="taught_groups", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-academic_year", "name"]
        verbose_name = "Groupe / classe"
        verbose_name_plural = "Groupes / classes"
        constraints = [models.UniqueConstraint(fields=["name", "academic_year"], name="uniq_group_year")]

    def __str__(self):
        return f"{self.name} ({self.academic_year})"

    def get_program_display(self):
        return PROGRAM_LABELS.get(self.program, self.program)

    @staticmethod
    def current_year():
        from django.utils import timezone

        today = timezone.localdate()
        start = today.year if today.month >= 9 else today.year - 1
        return f"{start}-{start + 1}"


class AccountDeletionRequest(models.Model):
    """Demande de suppression de compte faite par l'utilisateur (données personnelles)."""

    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        APPROVED = "approved", "Acceptée (compte anonymisé)"
        REJECTED = "rejected", "Refusée"
        CANCELLED = "cancelled", "Annulée"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="deletion_requests")
    user_label = models.CharField(max_length=200)
    reason = models.TextField("Motif", max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    admin_note = models.CharField("Réponse de l’administration", max_length=300, blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Demande de suppression de compte"
        verbose_name_plural = "Demandes de suppression de compte"


# ─── Atelier IA : tuteur et résumés ────────────────────────────────────


class AiConversation(models.Model):
    """Fil de discussion avec le tuteur IA (éventuellement rattaché à un module)."""

    class Mode(models.TextChoices):
        EXPLAIN = "explain", "Expliquer"
        SOLVE = "solve", "Résoudre pas à pas"
        HINT = "hint", "Me guider (indices)"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_conversations")
    course = models.ForeignKey("Course", on_delete=models.SET_NULL, null=True, blank=True, related_name="ai_conversations")
    title = models.CharField("Titre", max_length=160, default="Nouvelle question")
    mode = models.CharField("Mode", max_length=12, choices=Mode.choices, default=Mode.EXPLAIN)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Conversation avec le tuteur IA"
        verbose_name_plural = "Conversations avec le tuteur IA"

    def __str__(self):
        return self.title


class AiMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "Utilisateur"
        ASSISTANT = "assistant", "Tuteur IA"

    conversation = models.ForeignKey(AiConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField(blank=True)
    attachment = models.FileField(upload_to="ai/tuteur/%Y/%m/", blank=True)
    attachment_name = models.CharField(max_length=200, blank=True)
    attachment_kind = models.CharField(max_length=10, blank=True)  # image | pdf | text
    extracted_text = models.TextField(blank=True)
    engine = models.CharField(max_length=20, blank=True)  # llm | vision | offline | error
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.get_role_display()} — {self.content[:40]}"


class AiSummary(models.Model):
    """Résumé généré à partir d'un chapitre ou d'un fichier, dans le format choisi."""

    class Source(models.TextChoices):
        CHAPTER = "chapter", "Chapitre"
        FILE = "file", "Fichier importé"

    class Format(models.TextChoices):
        MINDMAP = "mindmap", "Carte mentale"
        SHEET = "sheet", "Fiche de révision"
        BULLETS = "bullets", "Points clés"
        PDF = "pdf", "PDF à télécharger"

    class Length(models.TextChoices):
        SHORT = "short", "Court"
        STANDARD = "standard", "Standard"
        DETAILED = "detailed", "Détaillé"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_summaries")
    source_kind = models.CharField(max_length=10, choices=Source.choices)
    course = models.ForeignKey("Course", on_delete=models.SET_NULL, null=True, blank=True, related_name="ai_summaries")
    chapter = models.ForeignKey("CourseChapter", on_delete=models.SET_NULL, null=True, blank=True, related_name="ai_summaries")
    source_name = models.CharField(max_length=200)
    source_file = models.FileField(upload_to="ai/resumes/%Y/%m/", blank=True)
    fmt = models.CharField("Format", max_length=10, choices=Format.choices, default=Format.SHEET)
    length = models.CharField("Longueur", max_length=10, choices=Length.choices, default=Length.STANDARD)
    title = models.CharField(max_length=200)
    data = models.JSONField(default=dict)
    engine = models.CharField(max_length=20, blank=True)  # llm | vision | extractive
    coverage = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Résumé IA"
        verbose_name_plural = "Résumés IA"

    def __str__(self):
        return self.title

