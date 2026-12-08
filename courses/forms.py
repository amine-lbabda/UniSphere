import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)

from .models import (
    Category,
    Choice,
    Course,
    CourseChapter,
    Question,
    Quiz,
    Resource,
    UserProfile,
)
from .roles import get_profile
from .programs import (
    DEPARTMENT_SLUGS,
    Filiere,
    PROGRAM_CHOICES,
    PROGRAM_GROUPS,
    ensure_departments,
    programs_for_department,
    programs_for_filiere,
)


class ProgramSelect(forms.Select):
    """Select with optgroups for parcours académiques."""

    def __init__(self, attrs=None):
        super().__init__(attrs=attrs, choices=PROGRAM_GROUPS)


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = [
            "title",
            "code",
            "short_description",
            "description",
            "category",
            "cover",
            "status",
            "is_visible",
            "level",
            "duration_hours",
            "required_courses",
            "prerequisites",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Ex. Programmation Python"}),
            "code": forms.TextInput(attrs={"placeholder": "Ex. INF101"}),
            "short_description": forms.TextInput(
                attrs={"placeholder": "Résumé du module"}
            ),
            "description": forms.Textarea(attrs={"rows": 6}),
            "prerequisites": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Ex. Bases d’algorithmique, INF101, notions de maths…",
                }
            ),
            "required_courses": forms.SelectMultiple(attrs={"size": 6}),
            "duration_hours": forms.NumberInput(attrs={"min": 1}),
            "level": forms.Select(),
            "category": forms.Select(attrs={"id": "id_category"}),
        }
        labels = {
            "category": "Département",
            "level": "Niveau destiné",
            "required_courses": "Modules prérequis",
            "prerequisites": "Prérequis (notes libres)",
            "is_visible": "Visible pour les étudiants",
        }
        help_texts = {
            "is_visible": "Décochez pour masquer le module aux étudiants (même s’il est publié).",
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        include_instructor = kwargs.pop("include_instructor", False)
        locked_level = kwargs.pop("locked_level", None)
        ensure_departments()
        super().__init__(*args, **kwargs)
        self._user = user
        self._include_instructor = include_instructor
        self._locked_level = locked_level

        # Uniquement les 4 départements officiels (ordre fixe)
        from django.db.models import Case, IntegerField, When

        preserved = Case(
            *[When(slug=s, then=i) for i, s in enumerate(DEPARTMENT_SLUGS)],
            output_field=IntegerField(),
        )
        self.fields["category"].queryset = Category.objects.filter(
            slug__in=DEPARTMENT_SLUGS
        ).order_by(preserved)
        self.fields["category"].required = True
        self.fields["category"].empty_label = "Choisir un département"
        self.fields["category"].widget.attrs["id"] = "id_category"

        # Niveaux filtrés selon le département sélectionné
        dept_slug = None
        if self.data.get("category"):
            try:
                cat = Category.objects.get(pk=self.data.get("category"))
                dept_slug = cat.slug
            except (Category.DoesNotExist, ValueError, TypeError):
                dept_slug = None
        elif self.instance and self.instance.pk and self.instance.category_id:
            dept_slug = self.instance.category.slug
        elif self.initial.get("category"):
            try:
                cat = self.initial["category"]
                dept_slug = cat.slug if hasattr(cat, "slug") else Category.objects.get(pk=cat).slug
            except Exception:
                dept_slug = None

        level_choices = programs_for_department(dept_slug) if dept_slug else []
        self.fields["level"].choices = [("", "Choisir d’abord un département")] + level_choices
        self.fields["level"].required = True
        self.fields["level"].help_text = (
            "Tous les étudiants de ce parcours verront le module dès qu’il est visible."
        )
        self.fields["level"].widget.attrs["id"] = "id_level"

        # Restrict teacher to assigned programmes (admin course form bypasses via include_instructor)
        from .models import teacher_assigned_program_codes
        from .programs import PROGRAM_LABELS

        if user and not include_instructor:
            assigned = set(teacher_assigned_program_codes(user))
            if locked_level:
                label = PROGRAM_LABELS.get(locked_level, locked_level)
                self.fields["level"].choices = [(locked_level, label)]
                self.fields["level"].initial = locked_level
                self.initial["level"] = locked_level
                self.fields["level"].disabled = True
            elif assigned:
                filtered = [
                    (c, lab)
                    for c, lab in self.fields["level"].choices
                    if c and c in assigned
                ]
                self.fields["level"].choices = filtered or [
                    ("", "Aucune classe affectée — contactez l’admin")
                ]

        # Nouveau module : publié par défaut pour que la classe cible le voie immédiatement
        if not self.instance.pk and "status" not in self.data:
            self.fields["status"].initial = Course.Status.PUBLISHED
        self.fields["prerequisites"].required = False
        self.fields["prerequisites"].help_text = (
            "Notes libres (compétences, outils…). Les modules structurés se choisissent ci-dessus."
        )
        self.fields["required_courses"].required = False
        req_qs = Course.objects.all().order_by("code")
        if self.instance and self.instance.pk:
            req_qs = req_qs.exclude(pk=self.instance.pk)
        if user and not include_instructor:
            req_qs = req_qs.filter(instructor=user)
        self.fields["required_courses"].queryset = req_qs
        self.fields["required_courses"].help_text = (
            "Sélectionnez les modules à réussir avant d’accéder pleinement à celui-ci."
        )
        if include_instructor:
            from django.db.models import Q

            User = get_user_model()
            self.fields["instructor"] = forms.ModelChoiceField(
                label="Enseignant responsable",
                queryset=User.objects.filter(
                    Q(profile__role=UserProfile.Role.TEACHER)
                    | Q(profile__role=UserProfile.Role.ADMIN)
                    | Q(is_staff=True)
                )
                .distinct()
                .order_by("last_name", "first_name", "username"),
                required=True,
                widget=forms.Select(attrs={"class": "form-control"}),
            )
            if self.instance and self.instance.pk and self.instance.instructor_id:
                self.fields["instructor"].initial = self.instance.instructor_id
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                continue
            css = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{css} form-control".strip()

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get("category")
        level = cleaned.get("level") or self._locked_level
        if self._locked_level:
            cleaned["level"] = self._locked_level
            level = self._locked_level
        if category and level:
            allowed = {c for c, _ in programs_for_department(category.slug)}
            if level not in allowed:
                self.add_error(
                    "level",
                    "Ce niveau ne correspond pas au département sélectionné.",
                )
        from .models import teacher_can_teach_program

        if self._user and not self._include_instructor and level:
            if not teacher_can_teach_program(self._user, level):
                self.add_error(
                    "level",
                    "Cette classe ne vous a pas été affectée par l’administrateur.",
                )
        # Admin form: the chosen teacher must already be assigned to this class.
        instructor = cleaned.get("instructor")
        if self._include_instructor and instructor and level:
            if not teacher_can_teach_program(instructor, level):
                name = instructor.get_full_name() or instructor.username
                self.add_error(
                    "level",
                    f"{name} n’est pas affecté(e) à la classe {level}. "
                    "Affectez d’abord la classe depuis sa fiche utilisateur.",
                )
        return cleaned


class ResourceForm(forms.ModelForm):
    class Meta:
        model = Resource
        fields = [
            "title",
            "resource_type",
            "description",
            "file",
            "url",
            "chapter",
            "target_level",
            "order",
            "is_required",
            "is_visible",
            "scheduled_at",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Titre de la ressource"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "url": forms.URLInput(attrs={"placeholder": "https://..."}),
            "order": forms.NumberInput(attrs={"min": 0}),
            "target_level": ProgramSelect(),
            "scheduled_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "chapter": forms.Select(),
        }
        labels = {
            "target_level": "Classe cible",
            "is_visible": "Visible pour les étudiants",
            "scheduled_at": "Publication programmée",
            "chapter": "Chapitre",
        }

    def __init__(self, *args, **kwargs):
        course = kwargs.pop("course", None)
        include_course = kwargs.pop("include_course", False)
        user = kwargs.pop("user", None)
        chapter = kwargs.pop("chapter", None)
        super().__init__(*args, **kwargs)
        self._course = course
        self.fields["target_level"].choices = PROGRAM_GROUPS
        self.fields["target_level"].required = True
        self.fields["scheduled_at"].required = False
        self.fields["scheduled_at"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
        ]
        # Chapter selector scoped to this course (optional)
        chapter_qs = CourseChapter.objects.none()
        if course is not None:
            chapter_qs = course.chapters.order_by("order", "id")
        elif self.instance and self.instance.pk and self.instance.course_id:
            chapter_qs = self.instance.course.chapters.order_by("order", "id")
        self.fields["chapter"].queryset = chapter_qs
        self.fields["chapter"].required = False
        self.fields["chapter"].empty_label = "— Non classé —"
        if chapter is not None and not self.is_bound:
            self.initial["chapter"] = getattr(chapter, "pk", chapter)
        if include_course:
            qs = Course.objects.select_related("instructor").order_by("code")
            if user is not None:
                qs = qs.filter(instructor=user)
            self.fields["course"] = forms.ModelChoiceField(
                label="Module",
                queryset=qs,
                required=True,
                widget=forms.Select(attrs={"class": "form-control"}),
            )
            if course:
                self.fields["course"].initial = course.pk
            elif self.instance and self.instance.pk:
                self.fields["course"].initial = self.instance.course_id
            # On POST / initial course: refresh chapter choices for selected course
            selected_course = course
            raw_course = self.data.get("course") if self.is_bound else None
            if raw_course:
                try:
                    selected_course = qs.filter(pk=int(raw_course)).first() or selected_course
                except (TypeError, ValueError):
                    pass
            if selected_course is not None:
                self.fields["chapter"].queryset = selected_course.chapters.order_by(
                    "order", "id"
                )
        if course and not self.initial.get("target_level") and not self.instance.pk:
            self.initial["target_level"] = course.level
        elif self.instance and self.instance.pk and not self.instance.target_level and course:
            self.initial["target_level"] = course.level
        if self.instance and self.instance.pk and self.instance.scheduled_at:
            from django.utils import timezone as dj_tz

            local = dj_tz.localtime(self.instance.scheduled_at)
            self.initial["scheduled_at"] = local.strftime("%Y-%m-%dT%H:%M")
            self.fields["scheduled_at"].widget.attrs["value"] = self.initial[
                "scheduled_at"
            ]
        for name, field in self.fields.items():
            if name in ("is_required", "is_visible"):
                field.widget.attrs["class"] = "form-check-input"
            else:
                css = field.widget.attrs.get("class", "")
                field.widget.attrs["class"] = f"{css} form-control".strip()

    def clean(self):
        cleaned = super().clean()
        rtype = cleaned.get("resource_type")
        file = cleaned.get("file")
        url = cleaned.get("url")
        if rtype == Resource.ResourceType.LINK and not url:
            self.add_error("url", "Une URL est obligatoire pour un lien.")
        if rtype in (
            Resource.ResourceType.PDF,
            Resource.ResourceType.DOCUMENT,
            Resource.ResourceType.VIDEO,
            Resource.ResourceType.PRESENTATION,
        ) and not file and not (self.instance and self.instance.file):
            if not url:
                self.add_error(
                    "file",
                    "Ajoutez un fichier ou une URL à cette ressource.",
                )
        if not cleaned.get("target_level"):
            self.add_error("target_level", "Choisissez la classe cible.")
        # A resource lives in its course, so it targets the course's class.
        course = cleaned.get("course") or self._course
        if course is None and self.instance.course_id:
            course = self.instance.course
        target = cleaned.get("target_level")
        if course is not None and target and target != course.level:
            self.add_error(
                "target_level",
                f"Cette ressource appartient au module {course.code}, enseigné en "
                f"{course.get_level_display()}. Choisissez cette classe.",
            )
        # Visibility mode from Studio UI radios
        mode = (self.data.get("publish_mode") or "").strip()
        scheduled_at = cleaned.get("scheduled_at")
        if mode == "visible":
            cleaned["is_visible"] = True
            cleaned["scheduled_at"] = None
        elif mode == "hidden":
            cleaned["is_visible"] = False
            cleaned["scheduled_at"] = None
        elif mode == "scheduled":
            cleaned["is_visible"] = True
            if not scheduled_at:
                self.add_error(
                    "scheduled_at",
                    "Choisissez la date et l’heure de publication.",
                )
        return cleaned


class CourseResourceRowForm(forms.ModelForm):
    """Une ressource ajoutée directement depuis le formulaire du module."""

    # Chapitre de rangement : « c<pk> » (chapitre existant), « n<i> » (nouveau chapitre
    # saisi dans le même formulaire) ou vide (sans chapitre).
    chapter_key = forms.CharField(
        required=False, max_length=20, widget=forms.HiddenInput(attrs={"data-res-chapter": ""})
    )

    def has_changed(self):
        # Le rangement seul ne fait pas une ressource : seuls les vrais champs comptent.
        return any(name != "chapter_key" for name in self.changed_data)

    class Meta:
        model = Resource
        fields = ["resource_type", "title", "file", "url"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Titre du document", "class": "form-control"}),
            "resource_type": forms.Select(attrs={"class": "form-control", "data-res-type": ""}),
            "file": forms.ClearableFileInput(attrs={"class": "form-control", "data-res-file": ""}),
            "url": forms.URLInput(attrs={"placeholder": "https://… (vidéo YouTube, PDF en ligne, site)", "class": "form-control"}),
        }
        labels = {"resource_type": "Type", "title": "Titre", "file": "Fichier", "url": "ou lien"}

    def clean(self):
        cleaned = super().clean()
        if not self.has_changed():
            return cleaned
        if not cleaned.get("title"):
            self.add_error("title", "Donnez un titre à ce document.")
        if not cleaned.get("file") and not cleaned.get("url"):
            self.add_error("file", "Ajoutez un fichier ou un lien.")
        if cleaned.get("resource_type") == Resource.ResourceType.LINK and not cleaned.get("url"):
            self.add_error("url", "Une URL est obligatoire pour un lien.")
        return cleaned


CourseResourceFormSet = forms.formset_factory(CourseResourceRowForm, extra=0, max_num=30, validate_max=True)


class CourseFilterForm(forms.Form):
    q = forms.CharField(
        required=False,
        label="Recherche",
        widget=forms.TextInput(
            attrs={
                "placeholder": "Rechercher un module…",
                "class": "form-control search-input",
            }
        ),
    )
    category = forms.ModelChoiceField(
        queryset=None,
        required=False,
        empty_label="Tous les départements",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    level = forms.ChoiceField(
        required=False,
        choices=[("", "Tous les parcours")] + PROGRAM_CHOICES,
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    status = forms.ChoiceField(
        required=False,
        choices=[("", "Tous les statuts")] + list(Course.Status.choices),
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    sort = forms.ChoiceField(
        required=False,
        choices=[
            ("recent", "Plus récents"),
            ("title", "Titre A→Z"),
            ("code", "Code"),
            ("hours", "Volume horaire"),
        ],
        widget=forms.Select(attrs={"class": "form-control"}),
        label="Tri",
    )

    def __init__(self, *args, **kwargs):
        from django.db.models import Case, IntegerField, When

        from .models import Category
        from .programs import DEPARTMENT_SLUGS, ensure_departments

        ensure_departments()
        super().__init__(*args, **kwargs)
        preserved = Case(
            *[When(slug=s, then=i) for i, s in enumerate(DEPARTMENT_SLUGS)],
            output_field=IntegerField(),
        )
        self.fields["category"].queryset = Category.objects.filter(
            slug__in=DEPARTMENT_SLUGS
        ).order_by(preserved)
        self.fields["level"].choices = [("", "Tous les parcours")] + [
            (group, opts) for group, opts in PROGRAM_GROUPS
        ]
        self.fields["sort"].initial = "recent"


class UniSphereLoginForm(AuthenticationForm):
    """Connexion unifiée étudiant / enseignant / admin + message compte désactivé."""

    account_type = forms.ChoiceField(
        label="Je me connecte en tant que",
        choices=(
            ("student", "Étudiant"),
            ("teacher", "Enseignant"),
            ("admin", "Admin"),
        ),
        initial="student",
        widget=forms.RadioSelect(attrs={"class": "auth-role-input"}),
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Identifiant ou mot de passe incorrect.",
        "inactive": (
            "Votre compte est désactivé. Veuillez contacter l’administrateur."
        ),
    }

    _ROLE_HINTS = {
        UserProfile.Role.STUDENT: "Étudiant",
        UserProfile.Role.TEACHER: "Enseignant",
        UserProfile.Role.ADMIN: "Admin",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {
                "class": "form-control auth-input",
                "placeholder": "Identifiant",
                "autocomplete": "username",
            }
        )
        self.fields["password"].widget.attrs.update(
            {
                "class": "form-control auth-input",
                "placeholder": "Mot de passe",
                "autocomplete": "current-password",
            }
        )
        self.fields["username"].label = "Identifiant"
        self.fields["password"].label = "Mot de passe"

    def clean(self):
        from .admin_tools import active_lock

        username = (self.data.get("username") or "").strip()
        user = get_user_model().objects.filter(username=username).first() if username else None
        lock = active_lock(user) if user else None
        if lock:
            from django.utils import timezone

            minutes = max(1, int((lock.locked_until - timezone.now()).total_seconds() // 60) + 1)
            raise forms.ValidationError(
                f"🔒 Compte temporairement verrouillé après plusieurs mots de passe incorrects. "
                f"Réessayez dans {minutes} min ou contactez l’administration.",
                code="locked",
            )
        return super().clean()

    def confirm_login_allowed(self, user):
        try:
            self._check_login_allowed(user)
        except forms.ValidationError:
            # Identifiants corrects mais connexion refusée (compte désactivé /
            # mauvais statut) → tracé dans l'historique des connexions.
            from .models import LoginHistory
            from .signals import client_ip

            req = self.request
            LoginHistory.objects.create(
                user=user,
                username=user.get_username(),
                event=LoginHistory.Event.FAILED,
                ip_address=client_ip(req),
                user_agent=(req.META.get("HTTP_USER_AGENT", "")[:300] if req else ""),
            )
            raise

    def _check_login_allowed(self, user):
        if not user.is_active:
            raise forms.ValidationError(
                self.error_messages["inactive"],
                code="inactive",
            )
        profile = get_profile(user)
        if profile and not profile.email_verified:
            raise forms.ValidationError(
                "Votre adresse email n’est pas encore confirmée. Cliquez sur le lien "
                "reçu sur votre email ESPRIT (pensez aux courriers indésirables).",
                code="email_not_verified",
            )
        account_type = self.cleaned_data.get("account_type") or "student"
        profile = get_profile(user)
        expected = {
            "student": UserProfile.Role.STUDENT,
            "teacher": UserProfile.Role.TEACHER,
            "admin": UserProfile.Role.ADMIN,
        }.get(account_type, UserProfile.Role.STUDENT)

        # Superuser = admin même si le profil n’est pas encore synchronisé
        actual = (
            UserProfile.Role.ADMIN
            if (account_type == "admin" and user.is_superuser)
            else profile.role
        )

        if actual != expected:
            hint = self._ROLE_HINTS.get(actual, "le bon statut")
            raise forms.ValidationError(
                f"Ce compte ne correspond pas au statut sélectionné. "
                f"Choisissez « {hint} » pour vous connecter.",
                code="role_mismatch",
            )


class StudentRegistrationForm(UserCreationForm):
    first_name = forms.CharField(
        label="Prénom",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        label="Nom",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email ESPRIT",
        widget=forms.EmailInput(
            attrs={
                "class": "form-control",
                "placeholder": "prenom.nom@esprit.tn",
            }
        ),
        help_text="Obligatoire : adresse institutionnelle …@esprit.tn",
    )
    phone = forms.CharField(
        label="Téléphone",
        required=False,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Ex. +216 20 000 000"}
        ),
    )
    photo = forms.ImageField(
        label="Photo de profil",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    gender = forms.ChoiceField(
        label="Sexe",
        choices=UserProfile.Gender.choices,
        widget=forms.RadioSelect(attrs={"class": "auth-role-input"}),
        error_messages={"required": "Indiquez votre sexe."},
    )
    filiere = forms.ChoiceField(
        label="Filière",
        choices=Filiere.CHOICES,
        widget=forms.Select(attrs={"class": "form-control", "id": "id_filiere"}),
    )
    academic_level = forms.ChoiceField(
        label="Année / spécialité",
        choices=PROGRAM_CHOICES,
        widget=forms.Select(attrs={"class": "form-control", "id": "id_academic_level"}),
    )
    face_descriptors = forms.CharField(
        widget=forms.HiddenInput(attrs={"id": "id_face_descriptors"}),
        required=False,
    )

    # Identifiant ESPRIT : 3 chiffres + JMT (masculin) / JFT (féminin) + 4 chiffres
    USERNAME_RE = re.compile(r"^\d{3}J([MF])T\d{4}$")

    class Meta:
        model = get_user_model()
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "password1",
            "password2",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("username", "password1", "password2"):
            self.fields[name].widget.attrs["class"] = "form-control"
        self.fields["username"].label = "Identifiant ESPRIT"
        self.fields["username"].help_text = ""
        self.fields["username"].widget.attrs.update(
            {"placeholder": "Ex. 123JMT4567 ou 123JFT4567", "autocomplete": "username"}
        )
        # Default program list = Info; JS will filter by filière
        self.fields["academic_level"].choices = programs_for_filiere(Filiere.INFO)

        # If POST includes filiere, rebuild program choices for validation
        if self.data.get("filiere"):
            self.fields["academic_level"].choices = programs_for_filiere(
                self.data.get("filiere")
            )

    def clean_email(self):
        # On garde la casse saisie (ex. MohamedMehdi.ACHOUR@esprit.tn) ;
        # les comparaisons restent insensibles à la casse.
        email = (self.cleaned_data.get("email") or "").strip()
        if not email.lower().endswith("@esprit.tn"):
            raise forms.ValidationError(
                "L’email doit être une adresse ESPRIT se terminant par @esprit.tn."
            )
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Cet email est déjà utilisé.")
        return email

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip().upper()
        if not self.USERNAME_RE.match(username):
            raise forms.ValidationError(
                "Format invalide : 3 chiffres + JMT (masculin) ou JFT (féminin) "
                "+ 4 chiffres. Exemple : 123JMT4567."
            )
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Cet identifiant est déjà utilisé.")
        from .models import PendingRegistration

        email = (self.data.get("email") or "").strip().lower()
        if (
            PendingRegistration.active()
            .filter(username__iexact=username)
            .exclude(email__iexact=email)
            .exists()
        ):
            raise forms.ValidationError(
                "Cet identifiant est déjà utilisé par une inscription en attente de confirmation."
            )
        return username

    def clean_face_descriptors(self):
        from django.conf import settings

        from .face import FaceError, build_enrollment

        raw = self.cleaned_data.get("face_descriptors") or ""
        if not raw:
            if getattr(settings, "FACE_REQUIRED_AT_SIGNUP", False):
                raise forms.ValidationError(
                    "Enregistrez votre visage avec la caméra avant de créer votre compte."
                )
            return None
        try:
            signature = build_enrollment(raw)
        except FaceError as exc:
            raise forms.ValidationError(str(exc))
        # Visage déjà utilisé par une autre inscription en attente ?
        from .face import distance, threshold
        from .models import PendingRegistration

        email = (self.data.get("email") or "").strip().lower()
        for p in PendingRegistration.active().exclude(email__iexact=email).exclude(
            face_descriptor=None
        ):
            if distance(signature, p.face_descriptor) <= threshold():
                raise forms.ValidationError(
                    "Ce visage est déjà associé à une autre inscription en cours."
                )
        return signature

    def clean(self):
        cleaned = super().clean()
        filiere = cleaned.get("filiere")
        program = cleaned.get("academic_level")
        valid = {code for code, _ in programs_for_filiere(filiere or "")}
        if program and program not in valid:
            self.add_error(
                "academic_level",
                "Ce parcours ne correspond pas à la filière choisie.",
            )
        username = cleaned.get("username")
        gender = cleaned.get("gender")
        if username and gender:
            letter = self.USERNAME_RE.match(username).group(1)
            if letter != gender:
                expected = "JMT" if gender == UserProfile.Gender.MALE else "JFT"
                self.add_error(
                    "username",
                    f"Pour le sexe « {dict(UserProfile.Gender.choices)[gender]} », "
                    f"l’identifiant doit contenir {expected} (ex. 123{expected}4567).",
                )
        return cleaned

    def create_pending(self):
        """
        Enregistre l'inscription EN ATTENTE (aucun compte créé) et renvoie
        (pending, token). Le compte sera créé au clic sur le lien reçu par email.
        """
        import secrets

        from django.contrib.auth.hashers import make_password

        from .models import PendingRegistration

        PendingRegistration.purge_expired()
        email = self.cleaned_data["email"]
        old = PendingRegistration.objects.filter(email__iexact=email).first()
        if old:  # nouvelle tentative avec le même email : remplace l'ancienne
            old.delete_with_photo()
        token = secrets.token_urlsafe(32)
        pending = PendingRegistration.objects.create(
            email=email,
            username=self.cleaned_data["username"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            password_hash=make_password(self.cleaned_data["password1"]),
            gender=self.cleaned_data["gender"],
            phone=self.cleaned_data.get("phone", ""),
            academic_level=self.cleaned_data["academic_level"],
            face_descriptor=self.cleaned_data.get("face_descriptors"),
            photo=self.cleaned_data.get("photo") or None,
            token_hash=PendingRegistration.hash_token(token),
        )
        return pending, token

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.role = UserProfile.Role.STUDENT
            profile.academic_level = self.cleaned_data["academic_level"]
            profile.phone = self.cleaned_data.get("phone", "")
            profile.gender = self.cleaned_data["gender"]
            profile.email_verified = False  # en attente du clic sur le lien reçu
            signature = self.cleaned_data.get("face_descriptors")
            if signature:
                from django.utils import timezone

                profile.face_descriptor = signature
                profile.face_enabled_at = timezone.now()
            if self.cleaned_data.get("photo"):
                profile.photo = self.cleaned_data["photo"]
            profile.save()
            # Évite le cache OneToOne créé par le signal (défaut 1A)
            user.profile = profile
        return user


class ProfileEditForm(forms.Form):
    """Front Office — modification du profil personnel (pas le type)."""

    first_name = forms.CharField(
        label="Prénom",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        label="Nom",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    phone = forms.CharField(
        label="Téléphone",
        required=False,
        max_length=30,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    photo = forms.ImageField(
        label="Photo de profil",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    skills = forms.CharField(
        label="Compétences",
        required=False,
        max_length=500,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Python, SQL, Réseaux…"}
        ),
        help_text="Séparées par des virgules — utilisées pour trouver des binômes compatibles.",
    )
    interests = forms.CharField(
        label="Centres d’intérêt",
        required=False,
        max_length=500,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "IA, Web, Finance…"}
        ),
    )
    bio = forms.CharField(
        label="Bio",
        required=False,
        max_length=600,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
    # ─── Profil professionnel (enseignants uniquement) ───
    department = forms.ChoiceField(
        label="Département",
        required=False,
        choices=[("", "—")] + list(UserProfile.Department.choices),
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    grade = forms.ChoiceField(
        label="Grade",
        required=False,
        choices=[("", "—")] + list(UserProfile.Grade.choices),
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    specialties = forms.CharField(
        label="Spécialités",
        required=False,
        max_length=300,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Intelligence artificielle, Bases de données…"}),
        help_text="Séparées par des virgules — visibles par vos étudiants.",
    )
    office = forms.CharField(
        label="Bureau",
        required=False,
        max_length=60,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Bloc E, bureau 204"}),
    )
    office_hours = forms.CharField(
        label="Heures de permanence",
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Mardi 14h–16h, jeudi 10h–12h"}),
    )

    TEACHER_FIELDS = ("department", "grade", "specialties", "office", "office_hours")
    STUDENT_FIELDS = ("skills", "interests")

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        profile = getattr(user, "profile", None) if user else None
        is_teacher = bool(profile and profile.role == UserProfile.Role.TEACHER)
        for name in (self.STUDENT_FIELDS if is_teacher else self.TEACHER_FIELDS):
            self.fields.pop(name, None)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        profile = getattr(self.user, "profile", None)
        if profile and profile.role == UserProfile.Role.STUDENT:
            if not email.endswith("@esprit.tn"):
                raise forms.ValidationError(
                    "L’email étudiant doit se terminer par @esprit.tn."
                )
        User = get_user_model()
        qs = User.objects.filter(email__iexact=email)
        if self.user:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError("Cet email est déjà utilisé.")
        return email

    def save(self):
        user = self.user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]
        user.save()
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.phone = self.cleaned_data.get("phone", "")
        if "skills" in self.fields:
            profile.skills = ", ".join(
                UserProfile._split_tags(self.cleaned_data.get("skills", ""))
            )
            profile.interests = ", ".join(
                UserProfile._split_tags(self.cleaned_data.get("interests", ""))
            )
        if "department" in self.fields:
            profile.department = self.cleaned_data.get("department") or ""
            profile.grade = self.cleaned_data.get("grade") or ""
            profile.specialties = ", ".join(
                UserProfile._split_tags(self.cleaned_data.get("specialties", ""))
            )
            profile.office = self.cleaned_data.get("office", "")
            profile.office_hours = self.cleaned_data.get("office_hours", "")
        profile.bio = self.cleaned_data.get("bio", "")
        photo = self.cleaned_data.get("photo")
        if photo:
            profile.photo = photo
        profile.save()
        user.profile = profile
        return user


class AdminUserCreateForm(forms.Form):
    """Back Office — création d’un utilisateur (CRUD)."""

    first_name = forms.CharField(
        label="Prénom",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        label="Nom",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    phone = forms.CharField(
        label="Téléphone",
        required=False,
        max_length=30,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    role = forms.ChoiceField(
        label="Type d’utilisateur",
        choices=UserProfile.Role.choices,
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    send_invitation = forms.BooleanField(
        label="Envoyer une invitation par email (recommandé)",
        required=False,
        initial=True,
        help_text="La personne choisit elle-même son mot de passe : vous ne le connaissez jamais.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    password = forms.CharField(
        label="Mot de passe",
        required=False,
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
        min_length=8,
    )
    password_confirm = forms.CharField(
        label="Confirmer le mot de passe",
        required=False,
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    student_id = forms.CharField(
        label="Matricule",
        required=False,
        max_length=40,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    academic_level = forms.ChoiceField(
        label="Parcours / spécialité",
        required=False,
        choices=[("", "—")] + list(PROGRAM_CHOICES),
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    photo = forms.ImageField(
        label="Photo",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    is_active = forms.BooleanField(
        label="Compte actif",
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Cet email est déjà utilisé.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password")
        p2 = cleaned.get("password_confirm")
        if not cleaned.get("send_invitation"):
            if not p1 and "password" not in self.errors:
                self.add_error("password", "Saisissez un mot de passe ou cochez « Envoyer une invitation ».")
            elif p1 and p1 != p2:
                self.add_error("password_confirm", "Les mots de passe ne correspondent pas.")
        role = cleaned.get("role")
        email = cleaned.get("email") or ""
        if role == UserProfile.Role.STUDENT and not cleaned.get("academic_level"):
            self.add_error(
                "academic_level",
                "Le parcours est requis pour un étudiant.",
            )
        if role == UserProfile.Role.STUDENT and email and not email.endswith("@esprit.tn"):
            self.add_error(
                "email",
                "Un étudiant doit avoir une adresse …@esprit.tn.",
            )
        return cleaned

    def save(self):
        User = get_user_model()
        email = self.cleaned_data["email"]
        base = email.split("@")[0].lower().replace(".", "_")[:20] or "user"
        username = base
        n = 1
        while User.objects.filter(username=username).exists():
            username = f"{base}{n}"
            n += 1
        user = User.objects.create_user(
            username=username,
            email=email,
            password=None if self.cleaned_data.get("send_invitation") else self.cleaned_data["password"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            is_active=bool(self.cleaned_data.get("is_active", True)),
        )
        role = self.cleaned_data["role"]
        if role == UserProfile.Role.ADMIN:
            user.is_staff = True
            user.save(update_fields=["is_staff"])
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = role
        profile.phone = self.cleaned_data.get("phone", "")
        profile.student_id = self.cleaned_data.get("student_id", "")
        profile.academic_level = self.cleaned_data.get("academic_level") or ""
        if self.cleaned_data.get("photo"):
            profile.photo = self.cleaned_data["photo"]
        profile.save()
        user.profile = profile
        return user


class AdminUserUpdateForm(forms.Form):
    """Back Office — modification d’un utilisateur (CRUD)."""

    first_name = forms.CharField(
        label="Prénom",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        label="Nom",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    phone = forms.CharField(
        label="Téléphone",
        required=False,
        max_length=30,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    role = forms.ChoiceField(
        label="Type d’utilisateur",
        choices=UserProfile.Role.choices,
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    student_id = forms.CharField(
        label="Matricule",
        required=False,
        max_length=40,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    academic_level = forms.ChoiceField(
        label="Parcours / spécialité",
        required=False,
        choices=[("", "—")] + list(PROGRAM_CHOICES),
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    photo = forms.ImageField(
        label="Photo",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    password = forms.CharField(
        label="Nouveau mot de passe",
        required=False,
        widget=forms.PasswordInput(
            attrs={"class": "form-control", "placeholder": "Laisser vide pour ne pas changer"}
        ),
        min_length=8,
    )
    is_active = forms.BooleanField(
        label="Compte actif",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        qs = get_user_model().objects.filter(email__iexact=email)
        if self.user:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError("Cet email est déjà utilisé.")
        return email

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        email = cleaned.get("email") or ""
        if role == UserProfile.Role.STUDENT and not cleaned.get("academic_level"):
            self.add_error(
                "academic_level",
                "Le parcours est requis pour un étudiant.",
            )
        if role == UserProfile.Role.STUDENT and email and not email.endswith("@esprit.tn"):
            self.add_error(
                "email",
                "Un étudiant doit avoir une adresse …@esprit.tn.",
            )
        return cleaned

    def save(self):
        user = self.user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]
        user.is_active = bool(self.cleaned_data.get("is_active"))
        role = self.cleaned_data["role"]
        if role == UserProfile.Role.ADMIN:
            user.is_staff = True
        pwd = self.cleaned_data.get("password")
        if pwd:
            user.set_password(pwd)
        user.save()
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = role
        profile.phone = self.cleaned_data.get("phone", "")
        profile.student_id = self.cleaned_data.get("student_id", "")
        profile.academic_level = self.cleaned_data.get("academic_level") or ""
        if self.cleaned_data.get("photo"):
            profile.photo = self.cleaned_data["photo"]
        profile.save()
        user.profile = profile
        return user


class QuizForm(forms.ModelForm):
    class Meta:
        model = Quiz
        fields = [
            "title",
            "description",
            "duration_minutes",
            "passing_score",
            "is_published",
            "due_date",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Ex. Contrôle continu n°1"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "duration_minutes": forms.NumberInput(attrs={"min": 1}),
            "passing_score": forms.NumberInput(attrs={"min": 0, "max": 100}),
            "due_date": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        include_course = kwargs.pop("include_course", False)
        course = kwargs.pop("course", None)
        course_queryset = kwargs.pop("course_queryset", None)
        super().__init__(*args, **kwargs)
        self.fields["due_date"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"]
        if include_course:
            qs = course_queryset
            if qs is None:
                qs = Course.objects.select_related("instructor").order_by("code")
            self.fields["course"] = forms.ModelChoiceField(
                label="Module",
                queryset=qs,
                required=True,
                widget=forms.Select(attrs={"class": "form-control"}),
            )
            if course:
                self.fields["course"].initial = course.pk
            elif self.instance and self.instance.pk:
                self.fields["course"].initial = self.instance.course_id
        for name, field in self.fields.items():
            if name == "is_published":
                field.widget.attrs["class"] = "form-check-input"
            else:
                css = field.widget.attrs.get("class", "")
                field.widget.attrs["class"] = f"{css} form-control".strip()


class QuestionForm(forms.ModelForm):
    class Meta:
        model = Question
        fields = ["text", "points", "order"]
        widgets = {
            "text": forms.Textarea(attrs={"rows": 3, "placeholder": "Énoncé de la question"}),
            "points": forms.NumberInput(attrs={"min": 1}),
            "order": forms.NumberInput(attrs={"min": 0}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            css = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{css} form-control".strip()


class ChoiceForm(forms.ModelForm):
    class Meta:
        model = Choice
        fields = ["text", "is_correct"]
        widgets = {
            "text": forms.TextInput(attrs={"placeholder": "Texte du choix"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].widget.attrs["class"] = "form-control"
        self.fields["is_correct"].widget.attrs["class"] = "form-check-input"


ChoiceFormSet = forms.inlineformset_factory(
    Question,
    Choice,
    form=ChoiceForm,
    extra=4,
    min_num=2,
    validate_min=True,
    can_delete=True,
)


def _mail_link_parts(protocol, domain):
    """Protocole et domaine des liens envoyés par email.

    Même règle que ``auth_views.site_link`` : SITE_URL (.env) est prioritaire,
    sinon « 127.0.0.1 » devient « localhost ». Outlook / Microsoft 365 (messagerie
    ESPRIT) met en quarantaine les mails dont les liens pointent vers une adresse
    IP brute — surtout un mail de réinitialisation de mot de passe.
    """
    from urllib.parse import urlsplit

    from django.conf import settings

    base = (getattr(settings, "SITE_URL", "") or "").strip().rstrip("/")
    if base:
        parts = urlsplit(base)
        if parts.scheme and parts.netloc:
            return {"protocol": parts.scheme, "domain": parts.netloc}
    domain = domain or ""
    if domain == "127.0.0.1" or domain.startswith("127.0.0.1:"):
        domain = "localhost" + domain[len("127.0.0.1"):]
    return {"protocol": protocol, "domain": domain}


class UniSpherePasswordResetForm(PasswordResetForm):
    """Mot de passe oublié : l'email du compte reçoit un lien sécurisé."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].label = "Adresse email du compte"
        self.fields["email"].widget.attrs.update(
            {
                "class": "form-control auth-input",
                "placeholder": "prenom.nom@esprit.tn",
                "autocomplete": "email",
            }
        )

    def send_mail(self, subject_template_name, email_template_name, context,
                  from_email, to_email, html_email_template_name=None):
        """Envoi du lien avec une nouvelle tentative et un journal lisible.

        Django masque toute erreur d'envoi (coupure SMTP passagère, etc.) : le
        lien n'arrivait alors jamais sans aucune trace. On réessaie une fois et
        on journalise le résultat, comme pour l'email de confirmation.
        """
        import logging
        import time

        from django.core.mail import EmailMultiAlternatives
        from django.template import loader

        log = logging.getLogger("unisphere.mail")
        context = dict(context, **_mail_link_parts(context.get("protocol"), context.get("domain")))
        subject = "".join(loader.render_to_string(subject_template_name, context).splitlines())
        msg = EmailMultiAlternatives(
            subject, loader.render_to_string(email_template_name, context), from_email, [to_email]
        )
        if html_email_template_name:
            msg.attach_alternative(loader.render_to_string(html_email_template_name, context), "text/html")
            from .mail_assets import attach_avatar

            attach_avatar(msg, "avatar-key")
        for attempt in (1, 2):
            try:
                msg.send()
                log.info("📧 Email de réinitialisation envoyé à %s", to_email)
                return
            except Exception as exc:  # SMTP indisponible, connexion coupée…
                log.error("❌ Échec d'envoi de l'email de réinitialisation à %s (essai %s) : %s",
                          to_email, attempt, exc)
                if attempt == 1:
                    time.sleep(2)


class UniSphereSetPasswordForm(SetPasswordForm):
    """Choix du nouveau mot de passe après clic sur le lien reçu par email."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Nouveau mot de passe"
        self.fields["new_password2"].label = "Confirmer le mot de passe"
        for name in ("new_password1", "new_password2"):
            self.fields[name].widget.attrs.update(
                {"class": "form-control auth-input", "autocomplete": "new-password"}
            )
