import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Avg, Count, Exists, OuterRef, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from ClubsApp.forms import (
    ClubAppealForm,
    ClubBoardFormSet,
    ClubForm,
    save_club_with_board,
)
from ClubsApp.models import Clubs, ClubsMembersBoard
from ClubsApp.querysets import (
    club_delete_queryset,
    club_list_queryset,
    club_update_queryset,
)
from EventsApp.forms import (
    EventParticipantFormSet,
    EventsForm,
    save_event_with_participants,
)
from EventsApp.models import Evenements
from EventsApp.querysets import event_list_queryset
from EventsApp.services import provision_event_room

from .forms import (
    ChoiceFormSet,
    CourseFilterForm,
    CourseForm,
    CourseResourceFormSet,
    ProfileEditForm,
    QuestionForm,
    QuizForm,
    ResourceForm,
    StudentRegistrationForm,
)
from .models import (
    Category,
    Course,
    Enrollment,
    Notification,
    Question,
    Quiz,
    QuizAttempt,
    Resource,
    ResourceView,
    UserProfile,
    assign_modules_for_student,
    make_course_available_to_program,
    sync_program_enrollments,
    teacher_assigned_program_codes,
    teacher_can_teach_program,
)
from .programs import PROGRAM_DEFS, PROGRAM_LABELS, Filiere, dept_levels_by_category_id
from .templatetags.unisphere import icon as _icon, resource_icon as _resource_icon
from .roles import (
    get_profile,
    student_required,
    teacher_required,
    user_is_admin,
    user_is_student,
    user_is_teacher,
)
from . import admin_views  # noqa: F401 — registered via urls


def _unread_count(user):
    if user.is_authenticated:
        return Notification.objects.filter(recipient=user, is_read=False).count()
    return 0


def _student_program(user):
    """Parcours de l'étudiant (ex. 1A, 3IA) ou None."""
    if not user_is_student(user):
        return None
    profile = get_profile(user)
    return profile.academic_level if profile else None


def _published_for_student(user):
    """Modules publiés ET visibles pour le parcours de l'étudiant."""
    program = _student_program(user)
    qs = Course.objects.filter(status=Course.Status.PUBLISHED, is_visible=True)
    if program:
        qs = qs.filter(level=program)
    else:
        qs = qs.none()
    return qs


def _student_visible_resources(course, program):
    """Ressources accessibles à un étudiant du parcours donné (chapter order)."""
    resources = course.resources.select_related("chapter").order_by(
        "chapter__order", "order", "created_at"
    )
    return [
        r
        for r in resources
        if r.is_available_to_students
        and (r.target_level or course.level) == program
    ]


def _wants_json(request):
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in (request.headers.get("Accept") or "")
    )


def _notify(recipient, title, message, level=Notification.Level.INFO, link="", course=None, kind=""):
    # `kind` vide : déduit du titre par Notification.save()
    return Notification.objects.create(
        recipient=recipient,
        title=title,
        message=message,
        level=level,
        link=link,
        course=course,
        kind=kind,
    )


def _notify_course_assigned(student, course):
    _notify(
        student,
        f"Nouveau module — {course.code}",
        f"« {course.title} » est disponible pour votre niveau ({course.get_level_display()}).",
        level=Notification.Level.INFO,
        link=course.get_absolute_url(),
        course=course,
    )


def _assign_course_to_class(course, *, notify=True):
    """Publie si besoin + inscrit tous les élèves du parcours cible."""
    return make_course_available_to_program(
        course,
        notify=notify,
        notify_callback=_notify_course_assigned if notify else None,
    )


PROGRESS_NOT_MEASURABLE = "Aucun contenu publié"


def _module_progress(user, course, quizzes=None):
    """
    Progression étudiant, uniquement à partir d'activité réellement enregistrée :
    documents ouverts depuis UniSphere (ResourceView) + quiz officiels réussis
    + séries d'exercices rendues, sur le total publié pour sa classe.

    « assessed » / « assessment_percent » ne regardent que les évaluations
    (quiz + séries) : ce sont eux qui décident des certificats et des prérequis,
    ouvrir des documents ne vaut pas réussite.
    """
    from .models import ExerciseSeries, ExerciseSubmission

    if quizzes is None:
        quizzes = course.quizzes.filter(is_published=True, is_practice=False)
    # Les appelants passent parfois tous les quiz publiés : on écarte ici
    # les quiz d'entraînement (générés par les étudiants) et les brouillons.
    quizzes = [q for q in quizzes if q.is_published and not q.is_practice]
    series_ids = list(
        ExerciseSeries.objects.filter(course=course, is_published=True).values_list(
            "pk", flat=True
        )
    )
    enrolled = bool(
        user
        and user.is_authenticated
        and Enrollment.objects.filter(student=user, course=course).exists()
    )
    program = getattr(getattr(user, "profile", None), "academic_level", "") or course.level
    resource_ids = [r.pk for r in _student_visible_resources(course, program)]

    passed = 0
    best_scores = {}
    if quizzes and enrolled:
        attempts = QuizAttempt.objects.filter(
            student=user, quiz__in=quizzes
        ).order_by("-score")
        for a in attempts:
            if a.quiz_id in best_scores:
                continue
            best_scores[a.quiz_id] = a
            if a.passed:
                passed += 1

    series_done = 0
    started = bool(best_scores)
    if series_ids and enrolled:
        subs = ExerciseSubmission.objects.filter(student=user, series_id__in=series_ids)
        series_done = subs.filter(
            status__in=[
                ExerciseSubmission.Status.SUBMITTED,
                ExerciseSubmission.Status.GRADED,
            ]
        ).count()
        started = started or subs.exists()

    opened_ids = set()
    if resource_ids and enrolled:
        opened_ids = set(
            ResourceView.objects.filter(student=user, resource_id__in=resource_ids)
            .values_list("resource_id", flat=True)
        )

    assessments_total = len(quizzes) + len(series_ids)
    assessments_done = passed + series_done
    items_total = len(resource_ids) + assessments_total
    items_done = len(opened_ids) + assessments_done
    measurable = enrolled and items_total > 0
    percent = round(items_done * 100 / items_total) if measurable else 0
    assessed = enrolled and assessments_total > 0
    assessment_percent = round(assessments_done * 100 / assessments_total) if assessed else 0

    if not enrolled:
        label = "Non inscrit"
    elif not measurable:
        label = PROGRESS_NOT_MEASURABLE
    elif percent >= 100:
        label = "Terminé"
    elif items_done or started:
        label = "En cours"
    else:
        label = "À commencer"

    return {
        "percent": percent,
        "measurable": measurable,
        "label": label,
        "items_total": items_total,
        "items_done": items_done,
        "resource_count": len(resource_ids),
        "resources_opened": len(opened_ids),
        "opened_ids": opened_ids,
        "quiz_count": len(quizzes),
        "quizzes_passed": passed,
        "series_count": len(series_ids),
        "series_done": series_done,
        "assessed": assessed,
        "assessment_percent": assessment_percent,
        "best_scores": best_scores,
    }


def _average_progress(progress_list):
    """Moyenne sur les seuls modules mesurables ; None si aucun ne l'est."""
    values = [p["percent"] for p in progress_list if p.get("measurable")]
    return round(sum(values) / len(values)) if values else None


# ─── Front Office ───────────────────────────────────────────


def role_home(request):
    """Après connexion : redirige selon le rôle."""
    if not request.user.is_authenticated:
        return redirect("login")
    if user_is_admin(request.user):
        return redirect("courses:admin_dashboard")
    if user_is_teacher(request.user):
        return redirect("courses:back_dashboard")
    if user_is_student(request.user):
        return redirect("courses:student_dashboard")
    return redirect("courses:front_home")


def signup(request):
    """Création de compte étudiant avec choix filière + année/spécialité."""
    if request.user.is_authenticated:
        return redirect("courses:role_home")
    if request.method == "POST":
        form = StudentRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            from .auth_views import send_registration_email

            # Aucun compte n'est créé ici : il le sera au clic sur le lien reçu.
            pending, token = form.create_pending()
            try:
                send_registration_email(request, pending, token)
            except Exception:
                pending.delete_with_photo()
                form.add_error(
                    None,
                    "L’email de confirmation n’a pas pu être envoyé. Vérifiez votre "
                    "adresse ESPRIT et réessayez dans quelques minutes.",
                )
            else:
                request.session["pending_verification_email"] = pending.email
                return redirect("verification_sent")
    else:
        form = StudentRegistrationForm()
    programs_by_filiere = {
        fil: [(c, lab) for c, lab, f, _ in PROGRAM_DEFS if f == fil]
        for fil in Filiere.LABELS
    }
    return render(
        request,
        "registration/signup.html",
        {
            "form": form,
            "programs_json": json.dumps(programs_by_filiere, ensure_ascii=False),
            "filiere_labels": Filiere.LABELS,
        },
    )


def _shell_layout(user):
    if user_is_admin(user):
        return "layouts/admin.html"
    if user_is_teacher(user):
        return "layouts/teacher.html"
    return "layouts/student.html"


@login_required
def profile_view(request):
    """Front Office — consulter mon profil."""
    profile = get_profile(request.user)
    return render(
        request,
        "courses/front/profile.html",
        {
            "profile": profile,
            "shell_layout": _shell_layout(request.user),
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
def profile_edit(request):
    """Front Office — modifier mes informations personnelles."""
    profile = get_profile(request.user)
    initial = {
        "first_name": request.user.first_name,
        "last_name": request.user.last_name,
        "email": request.user.email,
        "phone": profile.phone,
        "skills": profile.skills,
        "interests": profile.interests,
        "bio": profile.bio,
        "department": profile.department,
        "grade": profile.grade,
        "specialties": profile.specialties,
        "office": profile.office,
        "office_hours": profile.office_hours,
    }
    if request.method == "POST":
        form = ProfileEditForm(
            request.POST, request.FILES, user=request.user
        )
        if form.is_valid():
            form.save()
            messages.success(request, "Profil mis à jour avec succès.")
            return redirect("courses:profile")
    else:
        form = ProfileEditForm(user=request.user, initial=initial)
    return render(
        request,
        "courses/front/profile_edit.html",
        {
            "form": form,
            "profile": profile,
            "shell_layout": _shell_layout(request.user),
            "unread_notifications": _unread_count(request.user),
        },
    )


def _campus_map(student_program=None):
    """
    Real academic hierarchy for the home page:
    Département → Classe → Module → Chapitres (published + visible modules only).
    A student only gets links to the modules of their own class.
    """
    from .programs import DEPARTMENT_DEFS

    courses = (
        Course.objects.filter(status=Course.Status.PUBLISHED, is_visible=True)
        .select_related("category")
        .prefetch_related("chapters")
        .order_by("code")
    )
    by_level = {}
    for c in courses:
        by_level.setdefault(c.level, []).append(c)

    departments = []
    for dept in DEPARTMENT_DEFS:
        classes = []
        for code in dept["levels"]:
            mods = by_level.get(code, [])
            if not mods:
                continue
            classes.append(
                {
                    "code": code,
                    "label": PROGRAM_LABELS.get(code, code),
                    "modules": [
                        {
                            "code": m.code,
                            "title": m.title,
                            "hours": m.duration_hours,
                            "summary": m.short_description,
                            "chapters": [ch.title for ch in m.chapters.all()],
                            "url": (
                                m.get_absolute_url()
                                if student_program in (None, m.level)
                                else ""
                            ),
                        }
                        for m in mods
                    ],
                }
            )
        if classes:
            departments.append(
                {"slug": dept["slug"], "name": dept["name"], "classes": classes}
            )
    return departments


def front_home(request):
    is_student = user_is_student(request.user)
    student_program = _student_program(request.user) if is_student else None
    if is_student:
        assign_modules_for_student(request.user)

    campus = _campus_map(student_program if is_student else None)
    modules = [m for d in campus for cl in d["classes"] for m in cl["modules"]]
    context = {
        "campus": campus,
        "upcoming_events": event_list_queryset(request.user)
        .filter(end_date__gte=timezone.localdate())
        .order_by("start_date", "pk")[:3],
        "clubs": club_list_queryset(request.user)
        .filter(Active=True, accepted=True, status="accepted")
        .order_by("name")[:6],
        "stats": {
            "modules": len(modules),
            "chapters": sum(len(m["chapters"]) for m in modules),
            "classes": sum(len(d["classes"]) for d in campus),
            "teachers": UserProfile.objects.filter(
                role=UserProfile.Role.TEACHER
            ).count(),
            "students": UserProfile.objects.filter(
                role=UserProfile.Role.STUDENT
            ).count(),
        },
        "ticker": [f"{m['code']} · {m['title']}" for m in modules[:40]],
        "student_program": student_program,
        "student_program_label": PROGRAM_LABELS.get(student_program or "", ""),
    }
    return render(request, "courses/front/home.html", context)


def front_catalog(request):
    # Étudiant : UNIQUEMENT modules publiés de son parcours
    if user_is_student(request.user):
        assign_modules_for_student(request.user)
        courses = (
            _published_for_student(request.user)
            .select_related("category", "instructor")
            .annotate(
                res_count=Count("resources", distinct=True),
                chapter_count=Count("chapters", distinct=True),
            )
        )
        student_level = _student_program(request.user)
    else:
        courses = (
            Course.objects.filter(status=Course.Status.PUBLISHED, is_visible=True)
            .select_related("category", "instructor")
            .annotate(res_count=Count("resources", distinct=True))
        )
        student_level = None

    form = CourseFilterForm(request.GET or None)
    if form.is_valid():
        from .smart_features import apply_advanced_course_filters

        cleaned = dict(form.cleaned_data)
        # Students stay locked to their programme
        if user_is_student(request.user):
            cleaned.pop("level", None)
            cleaned.pop("status", None)
        courses = apply_advanced_course_filters(courses, cleaned)
    context = {
        "courses": courses,
        "form": form,
        "total": courses.count(),
        "student_level": student_level,
        "locked_to_level": user_is_student(request.user),
    }
    if user_is_student(request.user):
        # Cartes académiques avec progression réelle
        catalog_cards = []
        for course in courses:
            quizzes_c = list(course.quizzes.filter(is_published=True))
            prog = _module_progress(request.user, course, quizzes_c)
            catalog_cards.append(
                {
                    "course": course,
                    "progress": prog,
                    "res_count": getattr(course, "res_count", course.resources.count()),
                    # Teinte de reliure (décor) : stable par module.
                    "tone": course.pk % 8,
                }
            )
        context["catalog_cards"] = catalog_cards
        return render(request, "courses/student/catalog.html", context)
    return render(request, "courses/front/catalog.html", context)


def front_detail(request, slug):
    course = get_object_or_404(
        Course.objects.select_related("category", "instructor").prefetch_related(
            "resources", "quizzes", "required_courses", "chapters"
        ),
        slug=slug,
        status=Course.Status.PUBLISHED,
    )
    # Étudiant : publié + visible + parcours
    if user_is_student(request.user):
        if not course.is_visible:
            messages.error(request, "Ce module n’est pas accessible.")
            return redirect("courses:student_dashboard")
        program = _student_program(request.user)
        if course.level != program:
            messages.error(
                request,
                "Ce module n’est pas destiné à votre parcours.",
            )
            return redirect("courses:student_dashboard")
        assign_modules_for_student(request.user)

    if user_is_student(request.user):
        from .smart_features import recommend_courses

        related = [
            c for c in recommend_courses(request.user, limit=4) if c.pk != course.pk
        ][:3]
    else:
        related_qs = Course.objects.filter(
            status=Course.Status.PUBLISHED,
            is_visible=True,
            category=course.category,
        ).exclude(pk=course.pk)
        related = list(related_qs[:3])

    # Ressources : parcours + is_visible pour étudiants
    if user_is_student(request.user):
        from .learning import ensure_course_has_intro_chapter

        # Structure minimale si le cours a du contenu mais aucun chapitre
        ensure_course_has_intro_chapter(course)
        program = _student_program(request.user)
        visible_resources = _student_visible_resources(course, program)
    else:
        visible_resources = list(course.resources.all())

    published_quizzes = list(
        course.quizzes.filter(is_published=True, is_practice=False).order_by(
            "order", "id"
        )
    )
    enrolled = False
    module_progress = None
    quiz_cards = []
    learning_path = None
    resource_groups = []
    unassigned_resources = []
    practice_quizzes = []
    chapter_series = []
    if request.user.is_authenticated and user_is_student(request.user):
        return _render_module_book(request, course, visible_resources, published_quizzes, related)
    quiz_cards = [{"quiz": q, "attempt": None} for q in published_quizzes]
    resource_groups, unassigned_resources = _preview_resource_groups(
        visible_resources
    )

    layout = (
        _role_layout(request.user)
        if request.user.is_authenticated
        else "base.html"
    )
    return render(
        request,
        "courses/front/detail.html",
        {
            "course": course,
            "related": related,
            "visible_resources": visible_resources,
            "resource_groups": resource_groups,
            "unassigned_resources": unassigned_resources,
            "published_quizzes": published_quizzes,
            "quiz_cards": quiz_cards,
            "learning_path": learning_path,
            "enrolled": enrolled,
            "is_student_view": user_is_student(request.user),
            "module_progress": module_progress,
            "practice_quizzes": practice_quizzes,
            "chapter_series": chapter_series,
            "layout": layout,
        },
    )


def _render_module_book(request, course, visible_resources, published_quizzes, related):
    """Page module étudiant : le « livre » avec l’état réel de chaque élément."""
    from .models import ExerciseSeries, ExerciseSubmission
    from .module_book import build_module_book
    from .smart_features import maybe_issue_certificate, prerequisites_status

    enrolled = Enrollment.objects.filter(student=request.user, course=course).exists()
    latest = {}
    for a in QuizAttempt.objects.filter(
        student=request.user, quiz__course=course, quiz__is_practice=False
    ).order_by("-completed_at"):
        latest.setdefault(a.quiz_id, a)
    progress = _module_progress(request.user, course, published_quizzes)
    if progress["assessed"] and progress["percent"] >= 100:
        maybe_issue_certificate(request.user, course, progress)
    series = list(
        ExerciseSeries.objects.filter(course=course, is_published=True)
        .select_related("chapter").order_by("chapter__order", "order")
    )
    submissions = {
        s.series_id: s
        for s in ExerciseSubmission.objects.filter(student=request.user, series__course=course)
    }
    book = build_module_book(
        course, request.user, resources=visible_resources, quizzes=published_quizzes,
        series=series, latest_attempts=latest, submissions=submissions,
        opened_ids=progress["opened_ids"], track=enrolled,
    )
    practice_quizzes = list(
        course.quizzes.filter(is_practice=True, is_published=True, created_by=request.user)
        .order_by("-created_at")[:5]
    )
    return render(
        request,
        "courses/student/module.html",
        {
            "course": course,
            "book": book,
            "module_progress": progress,
            "enrolled": enrolled,
            "prereq": prerequisites_status(request.user, course),
            "practice_quizzes": practice_quizzes,
            "related": related,
            "is_preview": False,
        },
    )


@login_required
@student_required
@require_POST
def front_enroll(request, slug):
    """Inscription uniquement si le module publié cible le parcours de l'étudiant."""
    course = get_object_or_404(
        Course, slug=slug, status=Course.Status.PUBLISHED, is_visible=True
    )
    if course.level != _student_program(request.user):
        messages.error(
            request,
            "Ce module n’est pas destiné à votre parcours.",
        )
        return redirect("courses:student_dashboard")
    Enrollment.objects.get_or_create(student=request.user, course=course)
    _notify(
        request.user,
        f"Module affecté — {course.code}",
        f"Le module « {course.title} » est disponible dans votre espace.",
        level=Notification.Level.SUCCESS,
        link=course.get_absolute_url(),
        course=course,
    )
    messages.success(request, f"Module « {course.title} » ajouté à votre parcours.")
    return redirect("courses:front_detail", slug=slug)


@login_required
@student_required
def front_quiz_take(request, pk):
    quiz = get_object_or_404(
        Quiz.objects.select_related("course").prefetch_related(
            "questions__choices"
        ),
        pk=pk,
        is_published=True,
        course__status=Course.Status.PUBLISHED,
    )
    profile = get_profile(request.user)
    if quiz.course.level != profile.academic_level:
        messages.error(request, "Ce quiz ne correspond pas à votre niveau.")
        return redirect("courses:student_dashboard")
    if quiz.is_practice and quiz.created_by_id not in (None, request.user.id):
        messages.error(request, "Ce quiz d’entraînement ne vous est pas destiné.")
        return redirect("courses:front_detail", slug=quiz.course.slug)
    from .smart_features import maybe_issue_certificate, prerequisites_status

    prereq = prerequisites_status(request.user, quiz.course)
    if not prereq["ok"] and not quiz.is_practice:
        missing = ", ".join(c.code for c in prereq["missing"])
        messages.error(
            request,
            f"Prérequis non satisfaits pour ce module : {missing}.",
        )
        return redirect("courses:front_detail", slug=quiz.course.slug)
    if not Enrollment.objects.filter(student=request.user, course=quiz.course).exists():
        assign_modules_for_student(request.user)
    questions = list(quiz.questions.all())
    if request.method == "POST":
        total_points = 0
        earned = 0
        answers = {}
        for q in questions:
            total_points += q.points
            selected = request.POST.get(f"q_{q.pk}")
            answers[str(q.pk)] = selected
            if selected:
                choice = q.choices.filter(pk=selected, is_correct=True).first()
                if choice:
                    earned += q.points
        score = round((earned / total_points) * 100, 1) if total_points else 0
        passed = score >= quiz.passing_score
        attempt = QuizAttempt.objects.create(
            quiz=quiz,
            student=request.user,
            score=score,
            passed=passed,
            answers=answers,
        )
        _notify(
            request.user,
            f"Résultat quiz — {quiz.title}",
            f"Score : {score}% — {'Réussi' if passed else 'Non réussi'} (seuil {quiz.passing_score}%).",
            level=Notification.Level.SUCCESS if passed else Notification.Level.WARNING,
            link=f"/quiz/{quiz.pk}/resultat/{attempt.pk}/",
            course=quiz.course,
        )
        if not quiz.is_practice:
            cert = maybe_issue_certificate(request.user, quiz.course)
            if cert:
                messages.success(
                    request,
                    f"Certificat de réussite disponible pour {quiz.course.code}.",
                )
        return redirect("courses:front_quiz_result", quiz_pk=quiz.pk, attempt_pk=attempt.pk)

    return render(
        request,
        "courses/front/quiz_take.html",
        {
            "quiz": quiz,
            "questions": questions,
            "layout": "layouts/student.html",
        },
    )


@login_required
@student_required
def front_quiz_result(request, quiz_pk, attempt_pk):
    attempt = get_object_or_404(
        QuizAttempt.objects.select_related("quiz", "quiz__course"),
        pk=attempt_pk,
        quiz_id=quiz_pk,
        student=request.user,
    )
    quiz = attempt.quiz
    history = list(
        QuizAttempt.objects.filter(student=request.user, quiz=quiz).order_by("-completed_at")[:6]
    )
    progress = None if quiz.is_practice else _module_progress(request.user, quiz.course)
    return render(
        request,
        "courses/front/quiz_result.html",
        {
            "attempt": attempt,
            "quiz": quiz,
            "history": history,
            "progress": progress,
            "points": (
                round(attempt.score * sum(q.points for q in quiz.questions.all()) / 100)
            ),
            "max_points": sum(q.points for q in quiz.questions.all()),
            "layout": "layouts/student.html",
        },
    )


def _role_layout(user):
    if user_is_admin(user):
        return "layouts/admin.html"
    if user_is_teacher(user) and not user_is_student(user):
        return "layouts/teacher.html"
    if user_is_student(user):
        return "layouts/student.html"
    return "base.html"


@login_required
def front_notifications(request):
    """Notes académiques : non lues d’abord, filtrables par type réel (Notification.kind)."""
    base = Notification.objects.filter(recipient=request.user)
    kind = (request.GET.get("kind") or "").strip()
    valid = dict(Notification.Kind.choices)
    counts = {k: c for k, c in base.values_list("kind").annotate(c=Count("id")).values_list("kind", "c")}
    kinds = [(k, valid[k], counts[k]) for k in valid if counts.get(k)]
    notifs = base.filter(kind=kind) if kind in valid else base
    return render(
        request,
        "courses/shared/notifications.html",
        {
            "unread_list": list(notifs.filter(is_read=False)),
            "read_list": list(notifs.filter(is_read=True)[:30]),
            "kinds": kinds,
            "active_kind": kind if kind in valid else "",
            "total": base.count(),
            "layout": _role_layout(request.user),
        },
    )


@login_required
@require_POST
def front_notification_read(request, pk):
    notif = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])
    if notif.link:
        return redirect(notif.link)
    return redirect("courses:front_notifications")


@login_required
@require_POST
def front_notifications_read_all(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(
        is_read=True
    )
    messages.success(request, "Toutes les notifications ont été marquées comme lues.")
    return redirect("courses:front_notifications")


# ─── Espace étudiant ────────────────────────────────────────


def _dashboard_section_url(section):
    return f"{reverse('courses:student_dashboard')}?section={section}"


def _student_dashboard_activities(request):
    section = (
        request.POST.get("section", "overview")
        if request.method == "POST"
        else request.GET.get("section", "overview")
    )
    if section not in {"overview", "clubs", "events"}:
        section = "overview"

    context = {"section": section}
    action = request.POST.get("dashboard_action") if request.method == "POST" else None

    if section == "clubs":
        if action == "delete_club":
            club = get_object_or_404(
                club_delete_queryset(request.user),
                pk=request.POST.get("club_id"),
            )
            try:
                club.delete()
            except ProtectedError:
                messages.error(
                    request,
                    "Ce club ne peut pas être supprimé tant qu’il possède des événements.",
                )
            else:
                messages.success(request, "Le club a été supprimé.")
            return context, redirect(_dashboard_section_url(section))

        edit_club_id = request.POST.get("edit_club") or request.GET.get("edit_club")
        edit_club = (
            get_object_or_404(club_update_queryset(request.user), pk=edit_club_id)
            if edit_club_id
            else None
        )

        if action == "appeal_club":
            club = get_object_or_404(
                Clubs.objects.filter(status="rejected").filter(
                    Exists(
                        ClubsMembersBoard.objects.filter(
                            club_id=OuterRef("pk"),
                            member_id=request.user.pk,
                            board_role__iexact="chair",
                        )
                    )
                ),
                pk=request.POST.get("club_id"),
            )
            appeal_form = ClubAppealForm(request.POST, instance=club)
            if appeal_form.is_valid():
                club = appeal_form.save(commit=False)
                club.status = "pending"
                club.accepted = False
                club.Active = True
                club.save()
                messages.success(
                    request,
                    f"Votre appel pour le club {club.name} a été transmis pour examen.",
                )
                return context, redirect(_dashboard_section_url(section))
            context.update(
                appeal_form=appeal_form,
                appeal_club_id=club.pk,
            )

        save_club = action == "save_club"
        club_form = ClubForm(
            request.POST if save_club else None,
            instance=edit_club,
        )
        board_formset = ClubBoardFormSet(
            request.POST if save_club else None,
            instance=edit_club or Clubs(),
            prefix="board",
        )
        if save_club:
            if not request.user.is_authenticated:
                raise PermissionDenied
            if club_form.is_valid() and board_formset.is_valid():
                club = save_club_with_board(
                    club_form,
                    board_formset,
                    request.user,
                )
                messages.success(
                    request,
                    f"Le club {club.name} a été enregistré pour examen."
                    if edit_club is None
                    else f"Le club {club.name} a été modifié.",
                )
                return context, redirect(_dashboard_section_url(section))

        context.update(
            clubs=club_list_queryset(request.user).order_by("name"),
            club_form=club_form,
            club_board_formset=board_formset,
            edit_club=edit_club,
            appeal_form=context.get("appeal_form", ClubAppealForm()),
        )

    elif section == "events":
        can_create_event = request.user.is_superuser or ClubsMembersBoard.objects.filter(
            member_id=request.user.pk,
            board_role__iexact="chair",
        ).exists()

        if action == "delete_event":
            event = get_object_or_404(
                event_list_queryset(request.user).filter(can_manage=True),
                pk=request.POST.get("event_id"),
            )
            event.delete()
            messages.success(request, "L’événement a été supprimé.")
            return context, redirect(_dashboard_section_url(section))

        edit_event_id = request.POST.get("edit_event") or request.GET.get("edit_event")
        edit_event = (
            get_object_or_404(
                event_list_queryset(request.user).filter(can_manage=True),
                pk=edit_event_id,
            )
            if edit_event_id
            else None
        )
        if (action == "save_event" or edit_event) and not can_create_event:
            raise PermissionDenied

        can_save_event = can_create_event
        save_event = action == "save_event"
        event_form = (
            EventsForm(
                request.POST if save_event else None,
                instance=edit_event,
                user=request.user,
            )
            if can_save_event
            else None
        )
        participant_initial = (
            [{"participant": participant.pk} for participant in edit_event.participants.all()]
            if edit_event
            else []
        )
        participant_formset = (
            EventParticipantFormSet(
                request.POST if save_event else None,
                initial=participant_initial,
                prefix="participants",
            )
            if can_save_event
            else None
        )
        if save_event and event_form and participant_formset:
            if event_form.is_valid() and participant_formset.is_valid():
                try:
                    with transaction.atomic():
                        event = save_event_with_participants(
                            event_form,
                            participant_formset,
                        )
                        provision_event_room(event, request)
                except ValueError as error:
                    event_form.add_error(None, str(error))
                else:
                    messages.success(
                        request,
                        f"L’événement {event.title} a été enregistré.",
                    )
                    return context, redirect(_dashboard_section_url(section))

        context.update(
            events=event_list_queryset(request.user).order_by("start_date", "pk"),
            can_create_event=can_create_event,
            event_form=event_form,
            participant_formset=participant_formset,
            edit_event=edit_event,
        )

    return context, None


def _team_snapshot(user, space):
    """Projets d’équipe (app collaboration) pour les tableaux de bord globaux."""
    from collaboration.summary import team_snapshot
    return team_snapshot(user, space)


@login_required
@student_required
def student_dashboard(request):
    activity_context, activity_response = _student_dashboard_activities(request)
    if activity_response:
        return activity_response
    """Aujourd’hui — la journée de l’étudiant, à partir des seules données réelles."""
    from . import student_desk as desk
    from .smart_features import maybe_issue_certificate

    profile = get_profile(request.user)
    newly = assign_modules_for_student(request.user)
    for course in newly:
        _notify(
            request.user,
            f"Nouveau module — {course.code}",
            f"« {course.title} » a été affecté à votre niveau ({profile.get_academic_level_display()}).",
            level=Notification.Level.INFO,
            link=course.get_absolute_url(),
            course=course,
        )

    program = profile.academic_level
    my_courses = list(
        Course.objects.filter(
            enrollments__student=request.user,
            status=Course.Status.PUBLISHED,
            is_visible=True,
            level=program,
        )
        .select_related("category")
        .prefetch_related("quizzes")
        .annotate(chapter_count=Count("chapters", distinct=True))
        .order_by("code")
    )
    work = desk.upcoming_work(request.user, my_courses)
    busy = {w["course"].pk for w in work}

    course_cards = []
    for course in my_courses:
        prog = _module_progress(request.user, course, list(course.quizzes.all()))
        if prog["measurable"] and prog["percent"] >= 100:
            maybe_issue_certificate(request.user, course, prog)
        course_cards.append({"course": course, "progress": prog, "busy": course.pk in busy})
    # Les modules avec une échéance à venir d’abord, puis ceux en cours
    course_cards.sort(key=lambda c: (not c["busy"], not (c["progress"]["measurable"] and 0 < c["progress"]["percent"] < 100), c["course"].code))

    unread = Notification.objects.filter(recipient=request.user, is_read=False).count()
    measurable = [c for c in course_cards if c["progress"]["measurable"]]
    from .recommendations import personal_recommendations
    recommendations, learner = personal_recommendations(request.user, course_cards)
    return render(
        request,
        "courses/student/dashboard.html",
        {
            "profile": profile,
            "greeting": desk.greeting_now(),
            "today": timezone.localtime(),
            "subtitle": desk.day_subtitle(work, unread, desk.passed_this_week(request.user)),
            "work": work,
            "focus": work[0] if work else None,
            "course_cards": course_cards,
            "avg_progress": _average_progress([c["progress"] for c in course_cards]),
            "measurable_count": len(measurable),
            "finished_count": sum(1 for c in measurable if c["progress"]["percent"] >= 100),
            "recommendations": recommendations,
            "learner": learner,
            "team": _team_snapshot(request.user, "student"),
            "notes": desk.unread_notes(request.user),
            "unread": unread,
            "agenda": desk.agenda(work[:10]),
            "path": desk.curriculum_path(program),
            "milestones": desk.milestones(request.user, course_cards),
            **activity_context,
            "student_events_url": _dashboard_section_url("events"),
            "upcoming_events": event_list_queryset(request.user)
            .filter(end_date__gte=timezone.localdate())
            .order_by("start_date", "pk")[:4],
        },
    )


@login_required
@student_required
def student_resource_open(request, pk):
    """
    Ouvre une ressource pour l’étudiant et enregistre la consultation
    (progression « documents ouverts »). Accès vérifié comme pour la page module.
    """
    resource = _student_resource_or_404(request.user, pk)
    target = resource.file.url if resource.file else resource.url
    if not target:
        raise Http404("Ressource sans fichier ni lien")
    _record_resource_view(request.user, resource)
    return redirect(target)


def _student_resource_or_404(user, pk):
    """Ressource accessible à l’étudiant : module publié, visible, suivi, même classe."""
    resource = get_object_or_404(
        Resource.objects.select_related("course"),
        pk=pk,
        course__status=Course.Status.PUBLISHED,
        course__is_visible=True,
        course__enrollments__student=user,
    )
    program = _student_program(user)
    if (
        resource.course.level != program
        or not resource.is_available_to_students
        or (resource.target_level or resource.course.level) != program
    ):
        raise Http404("Ressource indisponible")
    return resource


def _record_resource_view(user, resource):
    from django.db.models import F

    view, created = ResourceView.objects.get_or_create(student=user, resource=resource)
    if not created:
        ResourceView.objects.filter(pk=view.pk).update(
            open_count=F("open_count") + 1, last_opened_at=timezone.now()
        )


@login_required
@student_required
@require_POST
def student_resource_seen(request, pk):
    """Lecture dans la page module (liseuse intégrée) : compte comme « document ouvert »."""
    resource = _student_resource_or_404(request.user, pk)
    _record_resource_view(request.user, resource)
    return JsonResponse({"ok": True})


@login_required
@xframe_options_sameorigin
def resource_file(request, pk):
    """
    Fichier d’une ressource servi « inline » pour la liseuse de la page module
    (PDF, vidéo, image). Étudiant : mêmes règles d’accès que l’ouverture ;
    enseignant : seulement les ressources de ses modules (aperçu).
    """
    if user_is_student(request.user):
        resource = _student_resource_or_404(request.user, pk)
    else:
        resource = get_object_or_404(Resource, pk=pk, course__instructor=request.user)
    if not resource.file:
        raise Http404("Ressource sans fichier")
    try:
        handle = resource.file.open("rb")
    except FileNotFoundError:
        raise Http404("Fichier introuvable")
    return FileResponse(handle, filename=resource.file.name.rsplit("/", 1)[-1])


@login_required
@student_required
def student_resources(request):
    """Ancienne bibliothèque séparée : les documents vivent désormais dans chaque module."""
    return redirect("courses:front_catalog")


@login_required
@student_required
def student_quizzes(request):
    assign_modules_for_student(request.user)
    course_ids = Enrollment.objects.filter(student=request.user).values_list(
        "course_id", flat=True
    )
    quizzes = Quiz.objects.filter(
        is_published=True,
        is_practice=False,
        course_id__in=course_ids,
    ).select_related("course")
    latest = {}
    for a in QuizAttempt.objects.filter(student=request.user, quiz__in=quizzes).order_by(
        "-completed_at"
    ):
        latest.setdefault(a.quiz_id, a)
    now = timezone.now()
    cards = []
    for q in quizzes:
        attempt = latest.get(q.id)
        cards.append({
            "quiz": q,
            "attempt": attempt,
            # échéance dépassée sans aucune tentative : la feuille est restée blanche
            "late": bool(q.due_date and q.due_date < now and not attempt),
        })
    return render(request, "courses/student/quizzes.html", {"cards": cards})


# Sentier de la montagne (Progression) : du pied du versant au sommet, en lacets.
CLIMB_TRAIL = [(30, 128), (122, 106), (62, 84), (130, 62), (82, 42), (100, 20)]


def _climb_point(percent):
    """Position du grimpeur sur le sentier pour un avancement réel de 0 à 100 %."""
    import math

    pts = CLIMB_TRAIL
    seg = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    target = sum(seg) * max(0, min(100, percent or 0)) / 100
    for (a, b), length in zip(zip(pts, pts[1:]), seg):
        if target <= length:
            t = target / length if length else 0
            return {"x": round(a[0] + (b[0] - a[0]) * t, 1), "y": round(a[1] + (b[1] - a[1]) * t, 1)}
        target -= length
    return {"x": pts[-1][0], "y": pts[-1][1]}


@login_required
@student_required
def student_charts(request):
    """Progression — par module, à partir de l’activité réelle (documents, quiz, séries)."""
    profile = get_profile(request.user)
    assign_modules_for_student(request.user)
    program = profile.academic_level
    my_courses = list(
        Course.objects.filter(
            enrollments__student=request.user,
            status=Course.Status.PUBLISHED,
            is_visible=True,
            level=program,
        )
        .select_related("category")
        .prefetch_related("quizzes")
        .order_by("code")
    )
    rows = []
    for course in my_courses:
        prog = _module_progress(request.user, course, list(course.quizzes.all()))
        rows.append({"course": course, "progress": prog, "climb": _climb_point(prog["percent"])})
    rows.sort(key=lambda r: (not r["progress"]["measurable"], -r["progress"]["percent"], r["course"].code))

    def total(key):
        return sum(r["progress"][key] for r in rows)

    attempts = list(
        QuizAttempt.objects.filter(student=request.user, quiz__is_practice=False)
        .select_related("quiz", "quiz__course")
        .order_by("completed_at")
    )
    return render(
        request,
        "courses/student/charts.html",
        {
            "profile": profile,
            "rows": rows,
            "avg_progress": _average_progress([r["progress"] for r in rows]),
            "finished": sum(1 for r in rows if r["progress"]["measurable"] and r["progress"]["percent"] >= 100),
            "measurable": sum(1 for r in rows if r["progress"]["measurable"]),
            "docs": (total("resources_opened"), total("resource_count")),
            "assessments": (
                total("quizzes_passed") + total("series_done"),
                total("quiz_count") + total("series_count"),
            ),
            "attempt_count": len(attempts),
            "chart_scores": json.dumps({
                "labels": [f"{a.quiz.course.code} · {a.completed_at:%d/%m}" for a in attempts[-12:]],
                "data": [round(a.score) for a in attempts[-12:]],
            }),
        },
    )


@login_required
@student_required
def student_results(request):
    """Relevé de notes : quiz (historique des tentatives) et séries corrigées, par module."""
    from .student_record import results_record

    return render(request, "courses/student/results.html", results_record(request.user))


@login_required
@student_required
def student_teachers(request):
    """Vestiaire des enseignants de l’étudiant : blouses, puis fiche publique de chacun."""
    from .control_center import student_teachers as build

    return render(request, "courses/student/teachers.html", build(request.user))


@login_required
@student_required
def student_classmates(request):
    """Mes collègues : la salle 3D des étudiants de ma classe, pour échanger cours et ressources."""
    from .classmates import classmates_room

    return render(request, "courses/student/classmates.html", {"room": classmates_room(request.user)})


# ─── Back Office (enseignants uniquement) ───────────────────


@login_required
@teacher_required
def back_dashboard(request):
    """Academic Studio — ce qui attend l’enseignant aujourd’hui (données réelles)."""
    from . import teacher_studio as studio
    from .student_desk import greeting_now

    to_grade_count, to_grade = studio.submissions_to_grade(request.user)
    attention_items = studio.attention(request.user)
    deadlines = studio.upcoming_deadlines(request.user)
    mine = Course.objects.filter(instructor=request.user)
    return render(
        request,
        "courses/back/dashboard.html",
        {
            "greeting": greeting_now(),
            "today": timezone.localtime(),
            "subtitle": studio.day_subtitle(to_grade_count, deadlines, attention_items),
            "to_grade_count": to_grade_count,
            "to_grade": to_grade,
            "attention_items": attention_items,
            "deadlines": deadlines[:8],
            "week_deadlines": sum(1 for d in deadlines if (d["due"] - timezone.now()).days < 7),
            "activity": studio.recent_activity(request.user),
            "class_cards": studio.class_cards(request.user),
            "team": _team_snapshot(request.user, "teacher"),
            "published_count": sum(1 for c in mine if c.is_student_accessible),
            "course_total": mine.count(),
        },
    )


@login_required
@teacher_required
def back_quizzes(request):
    quizzes = (
        # Quiz officiels seulement : les entraînements générés par les étudiants leur restent privés
        Quiz.objects.filter(course__instructor=request.user, is_practice=False)
        .select_related("course", "chapter")
        .annotate(
            attempt_count=Count("attempts", distinct=True),
            q_count=Count("questions", distinct=True),
            avg_score=Avg("attempts__score"),
            total_points=Sum("questions__points"),
        )
        .order_by("-updated_at")
    )
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip()
    course_id = (request.GET.get("course") or "").strip()
    if q:
        quizzes = quizzes.filter(
            Q(title__icontains=q)
            | Q(course__code__icontains=q)
            | Q(course__title__icontains=q)
        )
    if status == "published":
        quizzes = quizzes.filter(is_published=True)
    elif status == "draft":
        quizzes = quizzes.filter(is_published=False)
    elif status == "empty":
        quizzes = quizzes.filter(q_count=0)
    if course_id.isdigit():
        quizzes = quizzes.filter(course_id=int(course_id))

    quizzes = list(quizzes)
    all_mine = Quiz.objects.filter(course__instructor=request.user, is_practice=False).annotate(
        q_count=Count("questions"),
        attempt_count=Count("attempts"),
    )
    stats = {
        "total": all_mine.count(),
        "published": all_mine.filter(is_published=True).count(),
        "draft": all_mine.filter(is_published=False).count(),
        "empty": all_mine.filter(q_count=0).count(),
        "attempts": QuizAttempt.objects.filter(
            quiz__course__instructor=request.user
        ).count(),
    }
    # Hiérarchie Classe → Module → quiz, avec participation réelle
    passed = dict(
        QuizAttempt.objects.filter(quiz__in=[x.pk for x in quizzes], passed=True)
        .values("quiz").annotate(n=Count("student", distinct=True)).values_list("quiz", "n")
    )
    enrolled = dict(
        Course.objects.filter(instructor=request.user)
        .annotate(n=Count("enrollments", distinct=True)).values_list("pk", "n")
    )
    tree = {}
    for x in sorted(quizzes, key=lambda x: (x.course.level, x.course.code, x.order, x.pk)):
        x.passed_count = passed.get(x.pk, 0)
        x.enrolled_count = enrolled.get(x.course_id, 0)
        x.passed_ratio = round(x.passed_count * 100 / x.enrolled_count) if x.enrolled_count else 0
        cls = tree.setdefault(x.course.level, {"code": x.course.level, "courses": {}})
        cls["courses"].setdefault(x.course_id, {"course": x.course, "quizzes": []})["quizzes"].append(x)
    groups = [{"code": c["code"], "courses": list(c["courses"].values())} for c in tree.values()]

    courses = Course.objects.filter(instructor=request.user).order_by("code")
    return render(
        request,
        "courses/back/quizzes.html",
        {
            "quizzes": quizzes,
            "groups": groups,
            "stats": stats,
            "courses": courses,
            "q": q,
            "status": status,
            "course_id": course_id,
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
def back_quiz_create_standalone(request):
    """Créer un quiz en choisissant parmi ses modules."""
    my_courses = Course.objects.filter(instructor=request.user).order_by("code")
    if not my_courses.exists():
        messages.warning(request, "Créez d’abord un module avant d’ajouter un quiz.")
        return redirect("courses:back_course_create")
    if request.method == "POST":
        form = QuizForm(
            request.POST, include_course=True, course_queryset=my_courses
        )
        if form.is_valid():
            quiz = form.save(commit=False)
            quiz.course = form.cleaned_data["course"]
            quiz.save()
            if quiz.is_published:
                for enr in quiz.course.enrollments.select_related("student"):
                    _notify(
                        enr.student,
                        f"Nouveau quiz — {quiz.course.code}",
                        f"Le quiz « {quiz.title} » est disponible.",
                        level=Notification.Level.DEADLINE
                        if quiz.due_date
                        else Notification.Level.INFO,
                        link=f"/quiz/{quiz.pk}/",
                        course=quiz.course,
                    )
            messages.success(request, "Quiz créé. Ajoutez des questions.")
            return redirect("courses:back_quiz_detail", pk=quiz.pk)
    else:
        form = QuizForm(include_course=True, course_queryset=my_courses)
    return render(
        request,
        "courses/back/quiz_form.html",
        {
            "form": form,
            "course": None,
            "title": "Nouveau quiz",
            "select_course": True,
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
def back_students(request):
    """
    Étudiants regroupés par classe. Par défaut : la salle de classe en 3D
    (une table par étudiant, la pile de livres = sa progression mesurée) ;
    ?vue=tableau : la progression module par module.
    """
    if request.GET.get("vue") != "tableau":
        from .control_center import classroom

        rooms = [
            classroom(code, teacher=request.user, include_private=False)
            for code in teacher_assigned_program_codes(request.user)
        ]
        for room in rooms:
            for s in room["students"]:
                # Un livre par tranche de 10 % réellement mesurée — rien si non mesurable.
                s["books"] = range(round(s["average"] / 10)) if s["average"] is not None else range(0)
        return render(
            request,
            "courses/back/students.html",
            {"rooms": rooms, "view": "salle", "total": sum(len(r["students"]) for r in rooms)},
        )
    classes = []
    for code in teacher_assigned_program_codes(request.user):
        courses = list(
            Course.objects.filter(instructor=request.user, level=code)
            .prefetch_related("quizzes").order_by("code")
        )
        enrolled = (
            Enrollment.objects.filter(course__in=courses)
            .select_related("student", "student__profile")
            .order_by("student__last_name", "student__first_name", "student__username")
        )
        students = {}
        for e in enrolled:
            students.setdefault(e.student.pk, e.student)
        rows = []
        for student in students.values():
            cells = []
            for course in courses:
                prog = _module_progress(student, course, list(course.quizzes.all()))
                cells.append({"course": course, "progress": prog})
            measured = [c["progress"]["percent"] for c in cells if c["progress"]["measurable"]]
            rows.append({
                "student": student,
                "cells": cells,
                "average": round(sum(measured) / len(measured)) if measured else None,
            })
        classes.append({
            "code": code,
            "label": PROGRAM_LABELS.get(code, code),
            "courses": courses,
            "rows": rows,
        })
    return render(
        request,
        "courses/back/students.html",
        {"classes": classes, "view": "tableau", "total": sum(len(c["rows"]) for c in classes)},
    )


@login_required
@teacher_required
def back_course_list(request):
    assigned_codes = teacher_assigned_program_codes(request.user)
    active_level = (request.GET.get("level") or "").strip()
    if active_level and active_level not in assigned_codes:
        messages.error(
            request,
            "Cette classe ne vous a pas été affectée.",
        )
        return redirect("courses:back_course_list")

    base_qs = (
        Course.objects.filter(instructor=request.user)
        .select_related("category")
        .annotate(
            res_count=Count("resources", distinct=True),
            quiz_count=Count("quizzes", distinct=True),
            student_count=Count("enrollments", distinct=True),
            chapter_count=Count("chapters", distinct=True),
        )
        .order_by("-updated_at")
    )

    # Dossiers de classe : même calcul que le tableau de bord du Studio
    from .teacher_studio import class_cards as _class_cards

    class_cards = _class_cards(request.user)
    if not active_level:
        # Bibliothèque : une étagère par classe, chaque module y est un livre.
        shelf_books = {}
        for c in base_qs.filter(level__in=assigned_codes).order_by("code"):
            c.ready = c.readiness_score()
            shelf_books.setdefault(c.level, []).append(c)
        for card in class_cards:
            card["books"] = shelf_books.get(card["code"], [])

    courses = []
    stats = {
        "total": 0,
        "published": 0,
        "draft": 0,
        "archived": 0,
        "visible": 0,
        "hidden": 0,
        "students": 0,
        "resources": 0,
        "quizzes": 0,
    }
    form = CourseFilterForm(request.GET or None)
    visibility = (request.GET.get("visibility") or "").strip()
    resource_filter = (request.GET.get("resource") or "").strip()

    if active_level:
        courses = base_qs.filter(level=active_level)
        if form.is_valid():
            q = form.cleaned_data.get("q")
            category = form.cleaned_data.get("category")
            status = form.cleaned_data.get("status")
            if q:
                courses = courses.filter(
                    Q(title__icontains=q)
                    | Q(code__icontains=q)
                    | Q(description__icontains=q)
                )
            if category:
                courses = courses.filter(category=category)
            if status:
                courses = courses.filter(status=status)
        if visibility == "visible":
            courses = courses.filter(
                status=Course.Status.PUBLISHED, is_visible=True
            )
        elif visibility == "hidden":
            courses = courses.exclude(
                status=Course.Status.PUBLISHED, is_visible=True
            )
        if resource_filter == "hidden":
            courses = courses.filter(resources__is_visible=False).distinct()

        courses = list(courses)
        stats = {
            "total": len(courses),
            "published": sum(
                1 for c in courses if c.status == Course.Status.PUBLISHED
            ),
            "draft": sum(1 for c in courses if c.status == Course.Status.DRAFT),
            "archived": sum(
                1 for c in courses if c.status == Course.Status.ARCHIVED
            ),
            "visible": sum(1 for c in courses if c.is_student_accessible),
            "hidden": sum(1 for c in courses if not c.is_student_accessible),
            "students": sum(c.student_count for c in courses),
            "resources": sum(c.res_count for c in courses),
            "quizzes": sum(c.quiz_count for c in courses),
        }

    return render(
        request,
        "courses/back/course_list.html",
        {
            "class_cards": class_cards,
            "active_level": active_level,
            "active_level_label": PROGRAM_LABELS.get(active_level, active_level),
            "courses": courses,
            "form": form,
            "stats": stats,
            "visibility": visibility,
            "resource_filter": resource_filter,
            "status_choices": Course.Status.choices,
            "class_map": [
                {
                    "id": c.pk,
                    "code": c.code,
                    "title": c.title,
                    "state": c.studio_state,
                    "state_label": c.studio_state_label,
                    "ready": c.readiness_score(),
                    "chapters": c.chapter_count,
                    "resources": c.res_count,
                    "quizzes": c.quiz_count,
                    "students": c.student_count,
                    "url": reverse("courses:back_course_detail", args=[c.pk]),
                }
                for c in courses
            ],
            "unread_notifications": _unread_count(request.user),
        },
    )


def _course_resource_formset(request):
    # Sans lignes « res-* » (ancien client, API), le module s’enregistre seul.
    if request.method == "POST" and "res-TOTAL_FORMS" in request.POST:
        return CourseResourceFormSet(request.POST, request.FILES, prefix="res")
    return CourseResourceFormSet(prefix="res")


def _resources_valid(formset):
    return not formset.is_bound or formset.is_valid()


def _notify_new_resource(course, resource):
    """Prévient les étudiants de la classe quand une ressource leur devient visible."""
    if not resource.is_available_to_students or not course.is_student_accessible:
        return
    target = resource.target_level or course.level
    for enr in course.enrollments.select_related("student", "student__profile"):
        sp = getattr(enr.student, "profile", None)
        if sp and sp.academic_level == target:
            _notify(
                enr.student,
                f"Nouvelle ressource — {course.code}",
                f"« {resource.title} » (niveau {resource.get_target_level_display()}).",
                level=Notification.Level.INFO,
                link=course.get_absolute_url(),
                course=course,
            )


def _posted_new_chapters(request):
    """Nouveaux chapitres saisis dans le formulaire du module : [(clé « n<i> », titre)]."""
    keys = request.POST.getlist("chap_key")
    titles = request.POST.getlist("chap_title")
    return [
        (k, (t or "").strip()[:200])
        for k, t in zip(keys, titles)
        if k.startswith("n") and k[1:].isdigit()
    ]


def _save_course_chapters(course, request, formset):
    """
    Crée les nouveaux chapitres du formulaire (dans l'ordre saisi) et renvoie
    la table clé → chapitre (nouveaux « n<i> » et existants « c<pk> »). Un
    chapitre sans titre n'est créé que s'il contient au moins une ressource.
    """
    from django.db.models import Max

    from .models import CourseChapter

    used = set()
    if formset.is_bound:
        used = {
            f.cleaned_data.get("chapter_key") or ""
            for f in formset.forms
            if f.has_changed()
        }
    mapping = {f"c{ch.pk}": ch for ch in course.chapters.all()}
    # Chapitres existants renommés directement dans le formulaire du module
    for ch in mapping.values():
        new_title = (request.POST.get(f"chap_rename_{ch.pk}") or "").strip()[:200]
        if new_title and new_title != ch.title:
            ch.title = new_title
            ch.save(update_fields=["title"])
    order = course.chapters.aggregate(m=Max("order"))["m"] or 0
    count = len(mapping)
    created = []
    for key, title in _posted_new_chapters(request):
        if not title and key not in used:
            continue
        order += 1
        count += 1
        ch = CourseChapter.objects.create(course=course, title=title or f"Chapitre {count}", order=order)
        mapping[key] = ch
        created.append(ch)
    return mapping, created


def _save_course_resources(course, formset, notify, chapters=None):
    """Crée les ressources saisies dans le formulaire du module (lignes remplies seulement)."""
    from django.db.models import Max

    if not formset.is_bound:
        return []
    chapters = chapters or {}
    start = course.resources.aggregate(m=Max("order"))["m"] or 0
    created = []
    for f in formset.forms:
        if not f.has_changed():
            continue
        resource = f.save(commit=False)
        resource.course = course
        resource.chapter = chapters.get(f.cleaned_data.get("chapter_key") or "")
        start += 1
        resource.order = start
        resource.save()
        created.append(resource)
        if notify:
            _notify_new_resource(course, resource)
    return created


def _announce_structure(request, new_chapters, added):
    parts = []
    if new_chapters:
        n = len(new_chapters)
        parts.append(f"{n} chapitre{'s' if n > 1 else ''}")
    if added:
        n = len(added)
        parts.append(f"{n} ressource{'s' if n > 1 else ''}")
    if parts:
        messages.info(request, " et ".join(parts) + " ajouté" + ("s" if len(new_chapters) + len(added) > 1 else "") + " au module.")


def _form_chapters(request, course=None, mode="create"):
    """Ce que le formulaire affiche : chapitres existants (avec leurs ressources) et nouveaux."""
    existing = []
    loose = []
    if course is not None:
        resources = list(course.resources.order_by("order", "created_at"))
        for ch in course.chapters.order_by("order", "id"):
            existing.append({"key": f"c{ch.pk}", "chapter": ch, "resources": [r for r in resources if r.chapter_id == ch.pk]})
        loose = [r for r in resources if r.chapter_id is None]
    if request.method == "POST":
        new = _posted_new_chapters(request)
    else:
        new = [("n1", "")] if mode == "create" else []
    return {"existing_chapters": existing, "loose_resources": loose, "new_chapters": new}


def _course_form_context(**extra):
    ctx = {
        "dept_levels_json": json.dumps(
            dept_levels_by_category_id(), ensure_ascii=False
        ),
    }
    ctx.update(extra)
    return ctx


@login_required
@teacher_required
def back_course_create(request):
    locked_level = (
        request.POST.get("level") or request.GET.get("level") or ""
    ).strip()
    if locked_level and not teacher_can_teach_program(request.user, locked_level):
        messages.error(request, "Cette classe ne vous a pas été affectée.")
        return redirect("courses:back_course_list")
    if not locked_level:
        assigned = teacher_assigned_program_codes(request.user)
        if len(assigned) == 1:
            locked_level = assigned[0]
        elif not assigned:
            messages.warning(
                request,
                "Aucune classe ne vous a été affectée. Contactez l’administrateur.",
            )
            return redirect("courses:back_course_list")
        else:
            messages.info(
                request,
                "Ouvrez d’abord une classe, puis créez un cours dedans.",
            )
            return redirect("courses:back_course_list")

    res_formset = _course_resource_formset(request)
    if request.method == "POST":
        form = CourseForm(
            request.POST,
            request.FILES,
            user=request.user,
            locked_level=locked_level or None,
        )
        form_ok = form.is_valid()
        if _resources_valid(res_formset) and form_ok:
            course = form.save(commit=False)
            course.instructor = request.user
            if locked_level:
                course.level = locked_level
            if course.status == Course.Status.PUBLISHED and not course.published_at:
                course.published_at = timezone.now()
            if not teacher_can_teach_program(request.user, course.level):
                messages.error(request, "Cette classe ne vous a pas été affectée.")
                return redirect("courses:back_course_list")
            course.save()
            form.save_m2m()
            chapter_map, new_chapters = _save_course_chapters(course, request, res_formset)
            # Les étudiants reçoivent « module affecté » : pas une note par document en plus.
            added = _save_course_resources(course, res_formset, notify=False, chapters=chapter_map)
            newly = _assign_course_to_class(course, notify=True)
            _announce_structure(request, new_chapters, added)
            if course.is_student_accessible:
                messages.success(
                    request,
                    f"Module « {course.title} » créé et affecté à {course.get_level_display()} "
                    f"({len(newly)} nouvel(le)s inscrit(e)s).",
                )
            else:
                messages.success(
                    request,
                    f"Module « {course.title} » créé. Publiez-le et rendez-le visible "
                    f"pour l’affecter aux étudiants de {course.get_level_display()}.",
                )
            # Le livre est créé : on l'ouvre sur ses chapitres (ressources, quiz IA).
            return redirect(f"{reverse('courses:back_course_detail', args=[course.pk])}#chapitres")
    else:
        form = CourseForm(user=request.user, locked_level=locked_level or None)
    return render(
        request,
        "courses/back/course_form.html",
        _course_form_context(
            form=form,
            title="Nouveau module",
            mode="create",
            res_formset=res_formset,
            **_form_chapters(request, None, "create"),
            locked_level=locked_level,
            locked_level_label=PROGRAM_LABELS.get(locked_level, locked_level),
            unread_notifications=_unread_count(request.user),
        ),
    )


@login_required
@teacher_required
def back_course_detail(request, pk):
    course = get_object_or_404(
        Course.objects.select_related("category", "instructor")
        .prefetch_related(
            "resources__chapter", "quizzes", "chapters", "enrollments__student"
        )
        .annotate(
            res_count=Count("resources", distinct=True),
            quiz_count=Count("quizzes", distinct=True),
            student_count=Count("enrollments", distinct=True),
            chapter_count=Count("chapters", distinct=True),
        ),
        pk=pk,
        instructor=request.user,
    )
    if not teacher_can_teach_program(request.user, course.level):
        messages.error(request, "Cette classe ne vous a pas été affectée.")
        return redirect("courses:back_course_list")
    from .teacher_studio import course_follow

    return render(
        request,
        "courses/back/course_detail.html",
        {
            "course": course,
            "follow": course_follow(course),
            "status_choices": Course.Status.choices,
            "resource_type_choices": Resource.ResourceType.choices,
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
def back_course_edit(request, pk):
    course = get_object_or_404(Course, pk=pk, instructor=request.user)
    if not teacher_can_teach_program(request.user, course.level):
        messages.error(request, "Cette classe ne vous a pas été affectée.")
        return redirect("courses:back_course_list")
    res_formset = _course_resource_formset(request)
    if request.method == "POST":
        form = CourseForm(
            request.POST,
            request.FILES,
            instance=course,
            user=request.user,
            locked_level=course.level,
        )
        form_ok = form.is_valid()
        if _resources_valid(res_formset) and form_ok:
            course = form.save(commit=False)
            course.level = form.cleaned_data.get("level") or course.level
            if not teacher_can_teach_program(request.user, course.level):
                messages.error(request, "Cette classe ne vous a pas été affectée.")
                return redirect("courses:back_course_list")
            if course.status == Course.Status.PUBLISHED and not course.published_at:
                course.published_at = timezone.now()
            course.save()
            form.save_m2m()
            newly = _assign_course_to_class(course, notify=True)
            chapter_map, new_chapters = _save_course_chapters(course, request, res_formset)
            added = _save_course_resources(course, res_formset, notify=True, chapters=chapter_map)
            _announce_structure(request, new_chapters, added)
            if newly:
                messages.success(
                    request,
                    f"Module mis à jour · {len(newly)} étudiant(s) de "
                    f"{course.get_level_display()} inscrit(s).",
                )
            else:
                messages.success(request, "Module mis à jour.")
            return redirect("courses:back_course_detail", pk=course.pk)
    else:
        form = CourseForm(
            instance=course, user=request.user, locked_level=course.level
        )
    return render(
        request,
        "courses/back/course_form.html",
        _course_form_context(
            form=form,
            title=f"Modifier — {course.title}",
            mode="edit",
            course=course,
            res_formset=res_formset,
            **_form_chapters(request, course, "edit"),
            existing_resources=course.resources.select_related("chapter").order_by("order", "created_at"),
            locked_level=course.level,
            locked_level_label=course.get_level_display(),
            unread_notifications=_unread_count(request.user),
        ),
    )


@login_required
@teacher_required
@require_POST
def back_course_delete(request, pk):
    course = get_object_or_404(Course, pk=pk, instructor=request.user)
    title = course.title
    course.delete()
    messages.success(request, f"Module « {title} » supprimé.")
    return redirect("courses:back_course_list")


@login_required
@teacher_required
@require_POST
def back_course_status(request, pk):
    course = get_object_or_404(Course, pk=pk, instructor=request.user)
    new_status = request.POST.get("status")
    if new_status in dict(Course.Status.choices):
        course.status = new_status
        if new_status == Course.Status.PUBLISHED and not course.published_at:
            course.published_at = timezone.now()
        course.save(update_fields=["status", "published_at", "updated_at"])
        newly = []
        if course.is_student_accessible:
            newly = sync_program_enrollments(
                course, notify=True, notify_callback=_notify_course_assigned
            )
        msg = f"Statut passé à « {course.get_status_display()} »."
        if newly:
            msg += f" {len(newly)} étudiant(s) de {course.get_level_display()} inscrit(s)."
        messages.success(request, msg)
    return redirect("courses:back_course_detail", pk=course.pk)


@login_required
@teacher_required
@require_POST
def back_course_toggle_visibility(request, pk):
    course = get_object_or_404(Course, pk=pk, instructor=request.user)
    if "is_visible" in request.POST:
        raw = str(request.POST.get("is_visible", "")).lower()
        course.is_visible = raw in ("1", "true", "on", "yes")
    else:
        course.is_visible = not course.is_visible
    course.save(update_fields=["is_visible", "updated_at"])
    newly = _assign_course_to_class(course, notify=True)

    payload = {
        "ok": True,
        "is_visible": course.is_visible,
        "student_accessible": course.is_student_accessible,
        "label": course.visibility_label,
        "status": course.status,
        "status_display": course.get_status_display(),
        "studio_state": course.studio_state,
        "studio_state_label": course.studio_state_label,
        "enrolled": len(newly),
        "message": (
            f"Le module « {course.code} » est maintenant "
            f"{'visible pour les étudiants' if course.is_student_accessible else 'masqué aux étudiants'}"
            + (
                f" · {len(newly)} étudiant(s) inscrit(s) en {course.get_level_display()}."
                if newly
                else "."
            )
        ),
    }
    if _wants_json(request):
        return JsonResponse(payload)
    messages.success(request, payload["message"])
    next_url = request.POST.get("next") or reverse(
        "courses:back_course_detail", args=[course.pk]
    )
    return redirect(next_url)



def _preview_resource_groups(visible_resources):
    """Group student-visible resources by chapter for Preview as Student."""
    groups_map = {}
    unassigned = []
    for r in visible_resources:
        if r.chapter_id and r.chapter:
            bucket = groups_map.setdefault(
                r.chapter_id,
                {
                    "title": r.chapter.title,
                    "order": r.chapter.order,
                    "resources": [],
                },
            )
            bucket["resources"].append(r)
        else:
            unassigned.append(r)
    groups = sorted(groups_map.values(), key=lambda g: (g["order"], g["title"]))
    return groups, unassigned


def _preview_context(course, **extra):
    back = reverse("courses:back_course_detail", args=[course.pk])
    ctx = {
        "preview_back_url": back,
        "preview_edit_url": reverse("courses:back_course_edit", args=[course.pk]),
        "preview_builder_url": reverse(
            "courses:back_course_builder", args=[course.pk]
        ),
        "preview_course_url": reverse(
            "courses:back_course_preview", args=[course.pk]
        ),
        "preview_hint": (
            f"Vue Digital Student Desk de « {course.code} » : "
            "seul le contenu visible par les étudiants est affiché."
        ),
        "unread_notifications": 0,
    }
    ctx.update(extra)
    return ctx


@login_required
@teacher_required
def back_course_preview(request, pk):
    """Preview as Student — same gates/filters students get, Studio chrome escape."""
    course = get_object_or_404(
        Course.objects.select_related("category", "instructor").prefetch_related(
            "resources__chapter", "quizzes", "chapters"
        ),
        pk=pk,
        instructor=request.user,
    )
    program = course.level
    preview_blocked = not course.is_student_accessible
    if preview_blocked:
        visible_resources = []
        published_quizzes = []
    else:
        visible_resources = _student_visible_resources(course, program)
        published_quizzes = list(
            course.quizzes.filter(is_published=True, is_practice=False).order_by(
                "order", "id"
            )
        )
    from .learning import ensure_course_has_intro_chapter

    if not preview_blocked:
        ensure_course_has_intro_chapter(course)
        visible_resources = _student_visible_resources(course, program)
        published_quizzes = list(
            course.quizzes.filter(is_published=True, is_practice=False).order_by(
                "order", "id"
            )
        )
    from .models import ExerciseSeries
    from .module_book import build_module_book

    series = [] if preview_blocked else list(
        ExerciseSeries.objects.filter(course=course, is_published=True)
        .select_related("chapter").order_by("chapter__order", "order")
    )
    book = build_module_book(
        course, request.user, resources=visible_resources, quizzes=published_quizzes,
        series=series, latest_attempts={}, submissions={}, opened_ids=set(), track=False,
    )
    return render(
        request,
        "courses/student/module.html",
        {
            **_preview_context(course),
            "course": course,
            "book": book,
            "module_progress": None,
            "enrolled": True,
            "prereq": {"ok": True, "missing": [], "required": list(course.required_courses.all())},
            "practice_quizzes": [],
            "related": [],
            "is_preview": True,
            "preview_blocked": preview_blocked,
            "layout": "layouts/preview_student.html",
        },
    )


@login_required
@teacher_required
def back_resource_preview(request, pk):
    """Preview a single resource the way a student would encounter it."""
    resource = get_object_or_404(
        Resource.objects.select_related("course", "chapter", "course__category"),
        pk=pk,
        course__instructor=request.user,
    )
    course = resource.course
    student_sees = (
        course.is_student_accessible and resource.is_available_to_students
    )
    return render(
        request,
        "courses/back/resource_preview.html",
        {
            **_preview_context(
                course,
                preview_edit_url=reverse(
                    "courses:back_resource_edit", args=[resource.pk]
                ),
                preview_back_url=reverse("courses:back_resource_library"),
                preview_hint=(
                    f"Aperçu de la ressource « {resource.title} » : "
                    + (
                        "visible par les étudiants."
                        if student_sees
                        else "actuellement masquée aux étudiants."
                    )
                ),
            ),
            "resource": resource,
            "course": course,
            "student_sees": student_sees,
            "layout": "layouts/preview_student.html",
        },
    )


@login_required
@teacher_required
def back_quiz_preview(request, pk):
    """Read-only quiz preview as a student would see the take screen."""
    quiz = get_object_or_404(
        Quiz.objects.select_related("course").prefetch_related(
            "questions__choices"
        ),
        pk=pk,
        course__instructor=request.user,
    )
    course = quiz.course
    questions = list(quiz.questions.all())
    student_sees = course.is_student_accessible and quiz.is_published
    return render(
        request,
        "courses/front/quiz_take.html",
        {
            **_preview_context(
                course,
                preview_edit_url=reverse(
                    "courses:back_quiz_detail", args=[quiz.pk]
                ),
                preview_back_url=reverse(
                    "courses:back_quiz_detail", args=[quiz.pk]
                ),
                preview_hint=(
                    f"Aperçu du quiz « {quiz.title} » : "
                    + (
                        "publié pour les étudiants."
                        if student_sees
                        else "pas encore visible par les étudiants (non publié ou module masqué)."
                    )
                ),
            ),
            "quiz": quiz,
            "questions": questions,
            "is_preview": True,
            "student_sees": student_sees,
            "layout": "layouts/preview_student.html",
        },
    )


@login_required
@teacher_required
def back_resource_create(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, instructor=request.user)
    from .models import CourseChapter

    chapter = None
    chapter_raw = request.POST.get("chapter") or request.GET.get("chapter")
    if chapter_raw:
        try:
            chapter = CourseChapter.objects.get(pk=int(chapter_raw), course=course)
        except (CourseChapter.DoesNotExist, TypeError, ValueError):
            chapter = None

    if request.method == "POST":
        form = ResourceForm(
            request.POST, request.FILES, course=course, chapter=chapter
        )
        if form.is_valid():
            resource = form.save(commit=False)
            resource.course = course
            if not resource.target_level:
                resource.target_level = course.level
            # Respect selected chapter (already on form); fall back to query context
            if resource.chapter_id is None and chapter is not None:
                resource.chapter = chapter
            resource.save()
            # Notifier seulement si effectivement visible aux étudiants
            _notify_new_resource(course, resource)
            if _wants_json(request):
                return JsonResponse(
                    {
                        "ok": True,
                        "message": "Ressource créée.",
                        "resource": {
                            "id": resource.pk,
                            "title": resource.title,
                            "type": resource.get_resource_type_display(),
                            "type_key": resource.resource_type,
                            "icon": str(_icon(_resource_icon(resource.resource_type))),
                            "order": resource.order,
                            "chapter_id": resource.chapter_id,
                            "is_visible": resource.is_visible,
                            "visibility_label": resource.visibility_label,
                            "is_required": resource.is_required,
                            "target_level": resource.get_target_level_display(),
                            "edit_url": reverse(
                                "courses:back_resource_edit", args=[resource.pk]
                            ),
                            "toggle_url": reverse(
                                "courses:back_resource_toggle_visibility",
                                args=[resource.pk],
                            ),
                            "delete_url": reverse(
                                "courses:back_resource_delete", args=[resource.pk]
                            ),
                            "open_url": (
                                resource.url
                                or (resource.file.url if resource.file else "")
                            ),
                        },
                    }
                )
            messages.success(
                request,
                f"Resource « {resource.title} » created successfully.",
            )
            next_url = request.POST.get("next") or request.GET.get("next")
            if not next_url:
                if resource.chapter_id:
                    next_url = reverse(
                        "courses:back_chapter_detail", args=[resource.chapter_id]
                    )
                else:
                    next_url = reverse(
                        "courses:back_course_detail", args=[course.pk]
                    )
            return redirect(next_url)
        if _wants_json(request):
            return JsonResponse(
                {"ok": False, "errors": form.errors}, status=400
            )
    else:
        form = ResourceForm(course=course, chapter=chapter)
    return render(
        request,
        "courses/back/resource_form.html",
        {
            "form": form,
            "course": course,
            "chapter": chapter,
            "title": "Ajouter une ressource",
            "mode": "create",
            "standalone": False,
            "next_url": request.GET.get("next")
            or (
                reverse("courses:back_chapter_detail", args=[chapter.pk])
                if chapter
                else ""
            ),
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
@require_POST
def back_resource_toggle_visibility(request, pk):
    resource = get_object_or_404(
        Resource, pk=pk, course__instructor=request.user
    )
    if "is_visible" in request.POST:
        raw = str(request.POST.get("is_visible", "")).lower()
        resource.is_visible = raw in ("1", "true", "on", "yes")
    else:
        resource.is_visible = not resource.is_visible
    if resource.is_visible:
        resource.scheduled_at = None
    else:
        resource.scheduled_at = None
    resource.save(update_fields=["is_visible", "scheduled_at", "updated_at"])
    payload = {
        "ok": True,
        "is_visible": resource.is_visible,
        "student_accessible": resource.is_available_to_students,
        "label": resource.visibility_label,
        "studio_state": resource.studio_state,
        "studio_state_label": resource.studio_state_label,
        "message": (
            f"La ressource « {resource.title} » est maintenant "
            f"{'visible pour les étudiants' if resource.is_available_to_students else 'masquée aux étudiants'}."
        ),
    }
    if _wants_json(request):
        return JsonResponse(payload)
    messages.success(request, payload["message"])
    return redirect("courses:back_course_detail", pk=resource.course_id)


@login_required
@teacher_required
def back_resource_edit(request, pk):
    resource = get_object_or_404(
        Resource, pk=pk, course__instructor=request.user
    )
    if request.method == "POST":
        form = ResourceForm(
            request.POST, request.FILES, instance=resource, course=resource.course
        )
        if form.is_valid():
            resource = form.save()
            messages.success(request, "Ressource mise à jour.")
            next_url = request.POST.get("next") or request.GET.get("next")
            if not next_url:
                if resource.chapter_id:
                    next_url = reverse(
                        "courses:back_chapter_detail", args=[resource.chapter_id]
                    )
                else:
                    next_url = reverse("courses:back_resource_library")
            return redirect(next_url)
    else:
        form = ResourceForm(instance=resource, course=resource.course)
    return render(
        request,
        "courses/back/resource_form.html",
        {
            "form": form,
            "course": resource.course,
            "chapter": resource.chapter,
            "title": f"Modifier — {resource.title}",
            "resource": resource,
            "mode": "edit",
            "standalone": False,
            "next_url": request.GET.get("next")
            or (
                reverse("courses:back_chapter_detail", args=[resource.chapter_id])
                if resource.chapter_id
                else ""
            ),
            "unread_notifications": _unread_count(request.user),
        },
    )

@login_required
@teacher_required
@require_POST
def back_resource_delete(request, pk):
    resource = get_object_or_404(
        Resource, pk=pk, course__instructor=request.user
    )
    course_pk = resource.course_id
    title = resource.title
    resource.delete()
    messages.success(request, f"Resource « {title} » deleted.")
    next_url = request.POST.get("next")
    if next_url:
        return redirect(next_url)
    return redirect("courses:back_course_detail", pk=course_pk)


# ─── Quiz back office ───────────────────────────────────────


@login_required
@teacher_required
def back_quiz_create(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, instructor=request.user)
    if request.method == "POST":
        form = QuizForm(request.POST)
        if form.is_valid():
            quiz = form.save(commit=False)
            quiz.course = course
            quiz.save()
            if quiz.is_published:
                for enr in course.enrollments.select_related("student"):
                    _notify(
                        enr.student,
                        f"Nouveau quiz — {course.code}",
                        f"Le quiz « {quiz.title} » est disponible.",
                        level=Notification.Level.DEADLINE
                        if quiz.due_date
                        else Notification.Level.INFO,
                        link=f"/quiz/{quiz.pk}/",
                        course=course,
                    )
            messages.success(request, "Quiz créé. Ajoutez des questions.")
            return redirect("courses:back_quiz_detail", pk=quiz.pk)
    else:
        form = QuizForm()
    return render(
        request,
        "courses/back/quiz_form.html",
        {
            "form": form,
            "course": course,
            "title": "Nouveau quiz",
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
def back_quiz_detail(request, pk):
    quiz = get_object_or_404(
        Quiz.objects.select_related("course").prefetch_related(
            "questions__choices"
        ),
        pk=pk,
        course__instructor=request.user,
    )
    attempts_qs = quiz.attempts.select_related("student")
    attempt_stats = attempts_qs.aggregate(
        attempt_count=Count("id"),
        avg_score=Avg("score"),
        passed_count=Count("id", filter=Q(passed=True)),
    )
    q_stats = quiz.questions.aggregate(
        q_count=Count("id"),
        total_points=Sum("points"),
    )
    quiz.q_count = q_stats["q_count"] or 0
    quiz.attempt_count = attempt_stats["attempt_count"] or 0
    avg = attempt_stats["avg_score"] or 0
    total_pts = q_stats["total_points"] or 0
    passed_count = attempt_stats["passed_count"] or 0
    avg_points = round((avg / 100.0) * total_pts, 1) if total_pts else None
    attempts = list(attempts_qs.order_by("-completed_at")[:50])
    from .teacher_studio import quiz_insights

    return render(
        request,
        "courses/back/quiz_detail.html",
        {
            "insights": quiz_insights(quiz),
            "quiz": quiz,
            "course": quiz.course,
            "attempts": attempts,
            "avg_score": round(avg, 1) if attempt_stats["avg_score"] is not None else None,
            "avg_points": avg_points,
            "total_points": total_pts,
            "pass_rate": (
                round((passed_count / quiz.attempt_count) * 100, 1)
                if quiz.attempt_count
                else None
            ),
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
@require_POST
def back_quiz_toggle_publish(request, pk):
    quiz = get_object_or_404(Quiz, pk=pk, course__instructor=request.user)
    if "is_published" in request.POST:
        raw = str(request.POST.get("is_published", "")).lower()
        quiz.is_published = raw in ("1", "true", "on", "yes")
    else:
        quiz.is_published = not quiz.is_published
    quiz.save(update_fields=["is_published", "updated_at"])
    if quiz.is_published:
        for enr in quiz.course.enrollments.select_related("student"):
            _notify(
                enr.student,
                f"Quiz publié — {quiz.course.code}",
                f"« {quiz.title} » est maintenant disponible.",
                level=Notification.Level.DEADLINE
                if quiz.due_date
                else Notification.Level.INFO,
                link=f"/quiz/{quiz.pk}/",
                course=quiz.course,
            )
    payload = {
        "ok": True,
        "is_published": quiz.is_published,
        "label": "Publié" if quiz.is_published else "Brouillon",
        "message": (
            f"Le quiz « {quiz.title} » est maintenant "
            f"{'publié' if quiz.is_published else 'dépublié'}."
        ),
    }
    if _wants_json(request):
        return JsonResponse(payload)
    messages.success(request, payload["message"])
    return redirect("courses:back_quiz_detail", pk=quiz.pk)


@login_required
@teacher_required
def back_quiz_edit(request, pk):
    quiz = get_object_or_404(Quiz, pk=pk, course__instructor=request.user)
    if request.method == "POST":
        form = QuizForm(request.POST, instance=quiz)
        if form.is_valid():
            form.save()
            messages.success(request, "Quiz mis à jour.")
            return redirect("courses:back_quiz_detail", pk=quiz.pk)
    else:
        form = QuizForm(instance=quiz)
    return render(
        request,
        "courses/back/quiz_form.html",
        {
            "form": form,
            "course": quiz.course,
            "quiz": quiz,
            "title": f"Modifier — {quiz.title}",
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
@require_POST
def back_quiz_delete(request, pk):
    quiz = get_object_or_404(Quiz, pk=pk, course__instructor=request.user)
    course_pk = quiz.course_id
    quiz.delete()
    messages.success(request, "Quiz supprimé.")
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url == "list":
        return redirect("courses:back_quizzes")
    return redirect("courses:back_course_detail", pk=course_pk)


@login_required
@teacher_required
def back_question_create(request, quiz_pk):
    quiz = get_object_or_404(Quiz, pk=quiz_pk, course__instructor=request.user)
    if request.method == "POST":
        form = QuestionForm(request.POST)
        formset = ChoiceFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            question = form.save(commit=False)
            question.quiz = quiz
            question.save()
            formset.instance = question
            formset.save()
            if not question.choices.filter(is_correct=True).exists():
                messages.warning(
                    request,
                    "Question ajoutée, mais aucune réponse correcte n’est cochée.",
                )
            else:
                messages.success(request, "Question ajoutée.")
            return redirect("courses:back_quiz_detail", pk=quiz.pk)
    else:
        form = QuestionForm()
        formset = ChoiceFormSet()
    return render(
        request,
        "courses/back/question_form.html",
        {
            "form": form,
            "formset": formset,
            "quiz": quiz,
            "title": "Nouvelle question",
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
@require_POST
def back_question_delete(request, pk):
    question = get_object_or_404(
        Question, pk=pk, quiz__course__instructor=request.user
    )
    quiz_pk = question.quiz_id
    question.delete()
    messages.success(request, "Question supprimée.")
    return redirect("courses:back_quiz_detail", pk=quiz_pk)
