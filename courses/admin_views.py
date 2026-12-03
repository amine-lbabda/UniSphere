import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from django.core.paginator import Paginator

from .forms import (
    AdminUserCreateForm,
    AdminUserUpdateForm,
    ChoiceFormSet,
    CourseForm,
    QuestionForm,
    QuizForm,
    ResourceForm,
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
    TeacherProgramAssignment,
    UserProfile,
    make_course_available_to_program,
    sync_program_enrollments,
)
from .programs import PROGRAM_CHOICES, PROGRAM_GROUPS, PROGRAM_LABELS, dept_levels_by_category_id
from .roles import admin_required


def _chart(payload):
    return json.dumps(payload)


@login_required
@admin_required
def admin_dashboard(request):
    User = get_user_model()
    roles = {
        "students": UserProfile.objects.filter(role=UserProfile.Role.STUDENT).count(),
        "teachers": UserProfile.objects.filter(role=UserProfile.Role.TEACHER).count(),
        "admins": UserProfile.objects.filter(role=UserProfile.Role.ADMIN).count(),
    }
    status_counts = {
        s: Course.objects.filter(status=s).count()
        for s, _ in Course.Status.choices
    }
    level_counts = {
        label: Course.objects.filter(level=val, status=Course.Status.PUBLISHED).count()
        for val, label in Course._meta.get_field("level").choices
    }
    attempts = QuizAttempt.objects.all()
    passed = attempts.filter(passed=True).count()
    failed = attempts.filter(passed=False).count()
    avg_score = attempts.aggregate(a=Avg("score"))["a"] or 0

    # Last 14 days attempts
    days = []
    day_counts = []
    for i in range(13, -1, -1):
        day = timezone.localdate() - timedelta(days=i)
        days.append(day.strftime("%d/%m"))
        day_counts.append(
            QuizAttempt.objects.filter(completed_at__date=day).count()
        )

    cat_labels = []
    cat_values = []
    for cat in Category.objects.annotate(
        n=Count("courses", filter=Q(courses__status=Course.Status.PUBLISHED))
    ):
        cat_labels.append(cat.name)
        cat_values.append(cat.n)

    recent_users = User.objects.select_related("profile").order_by("-date_joined")[:6]
    recent_courses = Course.objects.select_related("instructor", "category")[:6]
    recent_attempts = QuizAttempt.objects.select_related(
        "student", "quiz", "quiz__course"
    )[:8]

    hour = timezone.localtime().hour
    if hour < 12:
        greeting = "Bonjour"
    elif hour < 18:
        greeting = "Bon après-midi"
    else:
        greeting = "Bonsoir"

    attention_items = []
    drafts = status_counts.get(Course.Status.DRAFT, 0)
    if drafts:
        attention_items.append(
            {
                "title": f"{drafts} module{'s' if drafts != 1 else ''} en brouillon",
                "detail": "À relire puis publier",
                "url": reverse("courses:admin_courses"),
                "icon": "📝",
                "tone": "warn",
            }
        )
    empty_quizzes = (
        Quiz.objects.annotate(qn=Count("questions")).filter(qn=0).count()
    )
    if empty_quizzes:
        attention_items.append(
            {
                "title": f"{empty_quizzes} quiz sans question",
                "detail": "Les étudiants ne peuvent pas passer un quiz vide",
                "url": reverse("courses:admin_quizzes"),
                "icon": "❓",
                "tone": "warn",
            }
        )
    inactive = User.objects.filter(is_active=False).count()
    if inactive:
        attention_items.append(
            {
                "title": f"{inactive} compte{'s' if inactive != 1 else ''} inactif{'s' if inactive != 1 else ''}",
                "detail": "Vérifier les comptes désactivés",
                "url": reverse("courses:admin_users"),
                "icon": "👤",
                "tone": "info",
            }
        )

    context = {
        "greeting": greeting,
        "attention_items": attention_items,
        "kpi": {
            "users": User.objects.count(),
            "courses": Course.objects.count(),
            "published": status_counts.get("published", 0),
            "drafts": drafts,
            "quizzes": Quiz.objects.count(),
            "enrollments": Enrollment.objects.count(),
            "attempts": attempts.count(),
            "resources": Resource.objects.count(),
            "avg_score": round(avg_score, 1),
        },
        "chart_roles": _chart({
            "labels": ["Étudiants", "Enseignants", "Admins"],
            "data": [roles["students"], roles["teachers"], roles["admins"]],
        }),
        "chart_status": _chart({
            "labels": [l for _, l in Course.Status.choices],
            "data": [status_counts[s] for s, _ in Course.Status.choices],
        }),
        "chart_levels": _chart({
            "labels": list(level_counts.keys()),
            "data": list(level_counts.values()),
        }),
        "chart_pass": _chart({
            "labels": ["Réussis", "Échoués"],
            "data": [passed, failed],
        }),
        "chart_activity": _chart({"labels": days, "data": day_counts}),
        "chart_categories": _chart({"labels": cat_labels, "data": cat_values}),
        "recent_users": recent_users,
        "recent_courses": recent_courses,
        "recent_attempts": recent_attempts,
    }
    return render(request, "courses/admin/dashboard.html", context)


@login_required
@admin_required
def admin_users(request):
    """Liste des utilisateurs — Read + recherche / filtres."""
    User = get_user_model()
    users = User.objects.select_related("profile").order_by("-date_joined")
    q = (request.GET.get("q") or "").strip()
    role = (request.GET.get("role") or "").strip()
    if q:
        users = users.filter(
            Q(username__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(email__icontains=q)
            | Q(profile__phone__icontains=q)
        )
    if role in dict(UserProfile.Role.choices):
        users = users.filter(profile__role=role)
    paginator = Paginator(users, 12)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "courses/admin/users.html",
        {
            "page": page,
            "users": page.object_list,
            "q": q,
            "role": role,
            "roles": UserProfile.Role.choices,
        },
    )


@login_required
@admin_required
def admin_user_create(request):
    """Create — ajouter un utilisateur."""
    if request.method == "POST":
        form = AdminUserCreateForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                f"Utilisateur « {user.get_full_name() or user.username} » créé.",
            )
            return redirect("courses:admin_user_detail", pk=user.pk)
    else:
        form = AdminUserCreateForm()
    return render(
        request,
        "courses/admin/user_form.html",
        {"form": form, "title": "Ajouter un utilisateur", "mode": "create"},
    )


@login_required
@admin_required
def admin_user_detail(request, pk):
    """Read — consulter un utilisateur."""
    User = get_user_model()
    user = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    profile, _ = UserProfile.objects.get_or_create(user=user)
    assigned = set(
        TeacherProgramAssignment.objects.filter(teacher=user).values_list(
            "program_code", flat=True
        )
    )
    return render(
        request,
        "courses/admin/user_detail.html",
        {
            "edit_user": user,
            "profile": profile,
            "program_choices": PROGRAM_CHOICES,
            "assigned_programs": assigned,
            "program_labels": PROGRAM_LABELS,
        },
    )


@login_required
@admin_required
@require_POST
def admin_user_assign_programs(request, pk):
    """Assign academic classes (programmes) to a teacher."""
    User = get_user_model()
    user = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    profile, _ = UserProfile.objects.get_or_create(user=user)
    if profile.role not in (UserProfile.Role.TEACHER, UserProfile.Role.ADMIN) and not user.is_superuser:
        messages.error(request, "Seuls les enseignants peuvent recevoir des classes.")
        return redirect("courses:admin_user_detail", pk=pk)

    valid = {code for code, _ in PROGRAM_CHOICES}
    selected = [
        code
        for code in request.POST.getlist("programs")
        if code in valid
    ]
    TeacherProgramAssignment.objects.filter(teacher=user).exclude(
        program_code__in=selected
    ).delete()
    for code in selected:
        TeacherProgramAssignment.objects.get_or_create(
            teacher=user, program_code=code
        )
    messages.success(
        request,
        f"{len(selected)} classe(s) affectée(s) à {user.get_full_name() or user.username}.",
    )
    return redirect("courses:admin_user_detail", pk=pk)


@login_required
@admin_required
def admin_user_edit(request, pk):
    """Update — modifier un utilisateur."""
    User = get_user_model()
    user = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    profile, _ = UserProfile.objects.get_or_create(user=user)
    initial = {
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "phone": profile.phone,
        "role": profile.role,
        "student_id": profile.student_id,
        "academic_level": profile.academic_level or "",
        "is_active": user.is_active,
    }
    if request.method == "POST":
        form = AdminUserUpdateForm(request.POST, request.FILES, user=user)
        if form.is_valid():
            form.save()
            messages.success(request, "Utilisateur mis à jour.")
            return redirect("courses:admin_user_detail", pk=user.pk)
    else:
        form = AdminUserUpdateForm(user=user, initial=initial)
    return render(
        request,
        "courses/admin/user_form.html",
        {
            "form": form,
            "title": f"Modifier — {user.get_full_name() or user.username}",
            "mode": "edit",
            "edit_user": user,
            "profile": profile,
        },
    )


@login_required
@admin_required
@require_POST
def admin_user_delete(request, pk):
    """Delete — supprimer un utilisateur."""
    User = get_user_model()
    user = get_object_or_404(User, pk=pk)
    if user.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas supprimer votre propre compte.")
        return redirect("courses:admin_users")
    label = user.get_full_name() or user.username
    user.delete()
    messages.success(request, f"Utilisateur « {label} » supprimé.")
    return redirect("courses:admin_users")


@login_required
@admin_required
@require_POST
def admin_user_toggle_active(request, pk):
    """Activer / désactiver un compte utilisateur."""
    User = get_user_model()
    user = get_object_or_404(User, pk=pk)
    if user.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas désactiver votre propre compte.")
        return redirect("courses:admin_users")
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    state = "activé" if user.is_active else "désactivé"
    messages.success(
        request,
        f"Compte « {user.get_full_name() or user.username} » {state}.",
    )
    next_url = request.POST.get("next") or ""
    if next_url == "detail":
        return redirect("courses:admin_user_detail", pk=user.pk)
    return redirect("courses:admin_users")


@login_required
@admin_required
def admin_courses(request):
    courses = Course.objects.select_related("instructor", "category").annotate(
        student_count=Count("enrollments", distinct=True),
        quiz_count=Count("quizzes", distinct=True),
        res_count=Count("resources", distinct=True),
    )
    return render(request, "courses/admin/courses.html", {"courses": courses})


@login_required
@admin_required
def admin_course_create(request):
    if request.method == "POST":
        form = CourseForm(
            request.POST, request.FILES, user=request.user, include_instructor=True
        )
        if form.is_valid():
            course = form.save(commit=False)
            course.instructor = form.cleaned_data["instructor"]
            if course.status == Course.Status.PUBLISHED and not course.published_at:
                course.published_at = timezone.now()
            course.save()
            form.save_m2m()
            newly = make_course_available_to_program(course)
            if course.is_student_accessible:
                messages.success(
                    request,
                    f"Module « {course.title} » créé · {len(newly)} élève(s) "
                    f"de {course.get_level_display()} inscrit(s).",
                )
            else:
                messages.success(request, f"Module « {course.title} » créé.")
            return redirect("courses:admin_courses")
    else:
        form = CourseForm(user=request.user, include_instructor=True)
    return render(
        request,
        "courses/admin/course_form.html",
        {
            "form": form,
            "title": "Nouveau module",
            "mode": "create",
            "dept_levels_json": json.dumps(
                dept_levels_by_category_id(), ensure_ascii=False
            ),
        },
    )


@login_required
@admin_required
def admin_course_edit(request, pk):
    course = get_object_or_404(Course, pk=pk)
    if request.method == "POST":
        form = CourseForm(
            request.POST,
            request.FILES,
            instance=course,
            user=request.user,
            include_instructor=True,
        )
        if form.is_valid():
            course = form.save(commit=False)
            course.instructor = form.cleaned_data["instructor"]
            if course.status == Course.Status.PUBLISHED and not course.published_at:
                course.published_at = timezone.now()
            course.save()
            form.save_m2m()
            newly = make_course_available_to_program(course)
            if newly:
                messages.success(
                    request,
                    f"Module « {course.code} » mis à jour · {len(newly)} élève(s) inscrit(s).",
                )
            else:
                messages.success(request, f"Module « {course.code} » mis à jour.")
            return redirect("courses:admin_courses")
    else:
        form = CourseForm(
            instance=course, user=request.user, include_instructor=True
        )
    return render(
        request,
        "courses/admin/course_form.html",
        {
            "form": form,
            "title": f"Modifier — {course.code}",
            "mode": "edit",
            "course": course,
            "dept_levels_json": json.dumps(
                dept_levels_by_category_id(), ensure_ascii=False
            ),
        },
    )


@login_required
@admin_required
@require_POST
def admin_course_delete(request, pk):
    course = get_object_or_404(Course, pk=pk)
    title = course.title
    course.delete()
    messages.success(request, f"Module « {title} » supprimé.")
    return redirect("courses:admin_courses")


@login_required
@admin_required
@require_POST
def admin_course_status(request, pk):
    course = get_object_or_404(Course, pk=pk)
    status = request.POST.get("status")
    if status in dict(Course.Status.choices):
        course.status = status
        if status == Course.Status.PUBLISHED and not course.published_at:
            course.published_at = timezone.now()
        course.save()
        newly = []
        if course.is_student_accessible:
            newly = sync_program_enrollments(course)
        msg = f"{course.code} → {course.get_status_display()}"
        if newly:
            msg += f" · {len(newly)} élève(s) de {course.get_level_display()} inscrit(s)"
        messages.success(request, msg)
    return redirect("courses:admin_courses")


@login_required
@admin_required
def admin_resources(request):
    resources = Resource.objects.select_related(
        "course", "course__instructor"
    ).order_by("course__code", "order", "title")
    return render(
        request, "courses/admin/resources.html", {"resources": resources}
    )


@login_required
@admin_required
def admin_resource_create(request):
    if request.method == "POST":
        form = ResourceForm(request.POST, request.FILES, include_course=True)
        if form.is_valid():
            resource = form.save(commit=False)
            resource.course = form.cleaned_data["course"]
            if not resource.target_level:
                resource.target_level = resource.course.level
            resource.save()
            messages.success(request, f"Ressource « {resource.title} » créée.")
            return redirect("courses:admin_resources")
    else:
        form = ResourceForm(include_course=True)
    return render(
        request,
        "courses/admin/resource_form.html",
        {"form": form, "title": "Nouvelle ressource", "mode": "create"},
    )


@login_required
@admin_required
def admin_resource_edit(request, pk):
    resource = get_object_or_404(Resource.objects.select_related("course"), pk=pk)
    if request.method == "POST":
        form = ResourceForm(
            request.POST,
            request.FILES,
            instance=resource,
            course=resource.course,
            include_course=True,
        )
        if form.is_valid():
            resource = form.save(commit=False)
            resource.course = form.cleaned_data["course"]
            resource.save()
            messages.success(request, "Ressource mise à jour.")
            return redirect("courses:admin_resources")
    else:
        form = ResourceForm(
            instance=resource, course=resource.course, include_course=True
        )
    return render(
        request,
        "courses/admin/resource_form.html",
        {
            "form": form,
            "title": f"Modifier — {resource.title}",
            "mode": "edit",
            "resource": resource,
        },
    )


@login_required
@admin_required
@require_POST
def admin_resource_delete(request, pk):
    resource = get_object_or_404(Resource, pk=pk)
    title = resource.title
    resource.delete()
    messages.success(request, f"Ressource « {title} » supprimée.")
    return redirect("courses:admin_resources")


@login_required
@admin_required
def admin_quizzes(request):
    quizzes = Quiz.objects.select_related("course", "course__instructor").annotate(
        attempt_count=Count("attempts"),
        question_n=Count("questions"),
    )
    return render(request, "courses/admin/quizzes.html", {"quizzes": quizzes})


@login_required
@admin_required
def admin_quiz_create(request):
    if request.method == "POST":
        form = QuizForm(request.POST, include_course=True)
        if form.is_valid():
            quiz = form.save(commit=False)
            quiz.course = form.cleaned_data["course"]
            quiz.save()
            messages.success(request, "Quiz créé. Ajoutez des questions.")
            return redirect("courses:admin_quiz_detail", pk=quiz.pk)
    else:
        form = QuizForm(include_course=True)
    return render(
        request,
        "courses/admin/quiz_form.html",
        {"form": form, "title": "Nouveau quiz", "mode": "create"},
    )


@login_required
@admin_required
def admin_quiz_detail(request, pk):
    quiz = get_object_or_404(
        Quiz.objects.select_related("course", "course__instructor").prefetch_related(
            "questions__choices", "attempts__student"
        ),
        pk=pk,
    )
    return render(
        request,
        "courses/admin/quiz_detail.html",
        {"quiz": quiz, "course": quiz.course},
    )


@login_required
@admin_required
def admin_quiz_edit(request, pk):
    quiz = get_object_or_404(Quiz.objects.select_related("course"), pk=pk)
    if request.method == "POST":
        form = QuizForm(
            request.POST,
            instance=quiz,
            include_course=True,
            course=quiz.course,
        )
        if form.is_valid():
            quiz = form.save(commit=False)
            quiz.course = form.cleaned_data["course"]
            quiz.save()
            messages.success(request, "Quiz mis à jour.")
            return redirect("courses:admin_quiz_detail", pk=quiz.pk)
    else:
        form = QuizForm(instance=quiz, include_course=True, course=quiz.course)
    return render(
        request,
        "courses/admin/quiz_form.html",
        {
            "form": form,
            "title": f"Modifier — {quiz.title}",
            "mode": "edit",
            "quiz": quiz,
            "course": quiz.course,
        },
    )


@login_required
@admin_required
@require_POST
def admin_quiz_delete(request, pk):
    quiz = get_object_or_404(Quiz, pk=pk)
    title = quiz.title
    quiz.delete()
    messages.success(request, f"Quiz « {title} » supprimé.")
    return redirect("courses:admin_quizzes")


@login_required
@admin_required
def admin_question_create(request, quiz_pk):
    quiz = get_object_or_404(Quiz.objects.select_related("course"), pk=quiz_pk)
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
            return redirect("courses:admin_quiz_detail", pk=quiz.pk)
    else:
        form = QuestionForm()
        formset = ChoiceFormSet()
    return render(
        request,
        "courses/admin/question_form.html",
        {
            "form": form,
            "formset": formset,
            "quiz": quiz,
            "title": "Nouvelle question",
        },
    )


@login_required
@admin_required
@require_POST
def admin_question_delete(request, pk):
    question = get_object_or_404(Question, pk=pk)
    quiz_pk = question.quiz_id
    question.delete()
    messages.success(request, "Question supprimée.")
    return redirect("courses:admin_quiz_detail", pk=quiz_pk)


@login_required
@admin_required
def admin_enrollments(request):
    enrollments = Enrollment.objects.select_related(
        "student", "course", "course__instructor"
    ).order_by("-enrolled_at")
    return render(
        request, "courses/admin/enrollments.html", {"enrollments": enrollments}
    )


@login_required
@admin_required
@require_POST
def admin_enrollment_delete(request, pk):
    enr = get_object_or_404(Enrollment, pk=pk)
    enr.delete()
    messages.success(request, "Inscription supprimée.")
    return redirect("courses:admin_enrollments")


@login_required
@admin_required
def admin_categories(request):
    categories = Category.objects.annotate(course_count=Count("courses"))
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        color = request.POST.get("color", "#3b5bdb")
        if name:
            Category.objects.get_or_create(name=name, defaults={"color": color})
            messages.success(request, f"Département « {name} » ajouté.")
            return redirect("courses:admin_categories")
    return render(
        request, "courses/admin/categories.html", {"categories": categories}
    )


@login_required
@admin_required
def admin_notifications(request):
    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        message = request.POST.get("message", "").strip()
        audience = request.POST.get("audience", "all")
        level = request.POST.get("level", Notification.Level.INFO)
        users = get_user_model().objects.filter(is_active=True)
        if audience == "students":
            users = users.filter(profile__role=UserProfile.Role.STUDENT)
        elif audience == "teachers":
            users = users.filter(profile__role=UserProfile.Role.TEACHER)
        if title and message:
            bulk = [
                Notification(
                    recipient=u,
                    title=title,
                    message=message,
                    level=level,
                    link="/notifications/",
                    kind=Notification.Kind.ANNOUNCEMENT,  # bulk_create ne passe pas par save()
                )
                for u in users
            ]
            Notification.objects.bulk_create(bulk)
            messages.success(request, f"Alerte envoyée à {len(bulk)} utilisateur(s).")
            return redirect("courses:admin_notifications")
        messages.error(request, "Titre et message requis.")
    return render(
        request,
        "courses/admin/notifications.html",
        {"levels": Notification.Level.choices},
    )


# ─── Classes & vestiaire (Academic Control Center) ──────────


@login_required
@admin_required
def admin_classes(request):
    """Toutes les classes, par département : portes de salle avec leurs vrais effectifs."""
    from .control_center import class_overview

    departments = class_overview()
    totals = {
        "classes": sum(len(d["classes"]) for d in departments),
        "students": sum(d["student_count"] for d in departments),
        "warnings": sum(1 for d in departments for c in d["classes"] if c["warnings"]),
    }
    return render(
        request, "courses/admin/classes.html", {"departments": departments, "totals": totals}
    )


@login_required
@admin_required
def admin_class_detail(request, code):
    """Salle de classe : une table par étudiant, le bureau des enseignants affectés."""
    from .control_center import classroom, teacher_card

    if code not in PROGRAM_LABELS:
        messages.error(request, "Cette classe n’existe pas.")
        return redirect("courses:admin_classes")
    room = classroom(code)
    teacher_cards = [teacher_card(t) for t in room["teachers"]]
    all_teachers = (
        get_user_model().objects.filter(profile__role=UserProfile.Role.TEACHER)
        .order_by("last_name", "first_name", "username")
    )
    return render(
        request,
        "courses/admin/class_detail.html",
        {
            "room": room,
            "teacher_cards": teacher_cards,
            "all_teachers": all_teachers,
            "assigned_ids": {t.pk for t in room["teachers"]},
        },
    )


@login_required
@admin_required
@require_POST
def admin_class_assign(request, code):
    """Affecte les enseignants cochés à la classe (TeacherProgramAssignment)."""
    if code not in PROGRAM_LABELS:
        messages.error(request, "Cette classe n’existe pas.")
        return redirect("courses:admin_classes")
    User = get_user_model()
    ids = [i for i in request.POST.getlist("teachers") if i.isdigit()]
    selected = list(User.objects.filter(pk__in=ids, profile__role=UserProfile.Role.TEACHER))
    keep = {t.pk for t in selected}
    removed = list(
        TeacherProgramAssignment.objects.filter(program_code=code)
        .exclude(teacher_id__in=keep).select_related("teacher")
    )
    still_teaching = [
        a.teacher.get_full_name() or a.teacher.username
        for a in removed
        if Course.objects.filter(instructor=a.teacher, level=code).exists()
    ]
    TeacherProgramAssignment.objects.filter(pk__in=[a.pk for a in removed]).delete()
    for t in selected:
        TeacherProgramAssignment.objects.get_or_create(teacher=t, program_code=code)
    messages.success(
        request,
        f"{len(selected)} enseignant{'s' if len(selected) > 1 else ''} affecté{'s' if len(selected) > 1 else ''} à {code}.",
    )
    if still_teaching:
        messages.warning(
            request,
            f"{', '.join(still_teaching)} garde{'nt' if len(still_teaching) > 1 else ''} des modules en {code} : "
            "réaffectez-les depuis la page Modules.",
        )
    return redirect("courses:admin_class_detail", code=code)


@login_required
@admin_required
def admin_teachers(request):
    """Vestiaire des enseignants : une blouse par enseignant, sa fiche au clic."""
    from .control_center import teacher_locker_room

    coats = teacher_locker_room()
    from .programs import DEPARTMENT_DEFS

    return render(
        request,
        "courses/admin/teachers.html",
        {
            "coats": coats,
            "departments": [{"slug": d["slug"], "name": d["name"], "slot": i} for i, d in enumerate(DEPARTMENT_DEFS)],
            "to_grade": sum(c["to_grade"] for c in coats),
            "unassigned": sum(1 for c in coats if not c["classes"]),
        },
    )
