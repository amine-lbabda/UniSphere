import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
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
    UserProfile,
    make_course_available_to_program,
    sync_program_enrollments,
)
from .admin_tools import audit, can_impersonate, user_snapshot
from .admin_tools import diff as audit_diff
from .auth_views import invitation_pending
from .models import AccountLock, AuditLog, StudentGroup
from .programs import PROGRAM_CHOICES
from .models import UserPreferences
from .programs import PROGRAM_GROUPS, dept_levels_by_category_id
from .roles import admin_required
from .teacher_ai import ai_enabled as llm_configured


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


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
        greeting = "Good morning"
    elif hour < 18:
        greeting = "Good afternoon"
    else:
        greeting = "Good evening"

    attention_items = []
    drafts = status_counts.get(Course.Status.DRAFT, 0)
    if drafts:
        attention_items.append(
            {
                "title": f"{drafts} module{'s' if drafts != 1 else ''} en brouillon",
                "detail": "À vérifier puis publier quand ils sont prêts",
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
                "title": f"{inactive} compte{'s' if inactive != 1 else ''} désactivé{'s' if inactive != 1 else ''}",
                "detail": "Vérifier les comptes désactivés",
                "url": reverse("courses:admin_users"),
                "icon": "👤",
                "tone": "info",
            }
        )

    from .intelligence import inactive_accounts
    from .models import LoginHistory

    dormant = len(inactive_accounts(days=30))
    if dormant:
        attention_items.append(
            {
                "title": f"{dormant} compte{'s' if dormant != 1 else ''} sans connexion depuis plus de 30 jours",
                "detail": "Détection des comptes inactifs",
                "url": reverse("courses:admin_inactive_users"),
                "icon": "💤",
                "tone": "info",
            }
        )
    failed_logins = LoginHistory.objects.filter(
        event=LoginHistory.Event.FAILED,
        created_at__gte=timezone.now() - timedelta(days=1),
    ).count()
    if failed_logins >= 5:
        attention_items.append(
            {
                "title": f"{failed_logins} connexions échouées en 24 h",
                "detail": "Consultez l’historique des connexions",
                "url": reverse("courses:admin_login_history") + "?event=failed",
                "icon": "🔐",
                "tone": "warn",
            }
        )
    login_counts = [
        LoginHistory.objects.filter(
            event=LoginHistory.Event.LOGIN,
            created_at__date=timezone.localdate() - timedelta(days=i),
        ).count()
        for i in range(13, -1, -1)
    ]

    context = {
        "chart_logins": _chart({"labels": days, "data": login_counts}),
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
            "logins_today": login_counts[-1],
            "active_7d": User.objects.filter(
                last_login__gte=timezone.now() - timedelta(days=7)
            ).count(),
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
    status = (request.GET.get("status") or "").strip()
    level = (request.GET.get("level") or "").strip()
    sort = (request.GET.get("sort") or "").strip()
    # Chaque mot doit apparaître dans au moins un champ : « Omar Sassi »,
    # « sassi omar », « 1GC omar » ou « 241JFT » fonctionnent.
    for term in q.split():
        users = users.filter(
            Q(username__icontains=term)
            | Q(first_name__icontains=term)
            | Q(last_name__icontains=term)
            | Q(email__icontains=term)
            | Q(profile__phone__icontains=term)
            | Q(profile__student_id__icontains=term)
            | Q(profile__academic_level__icontains=term)
            | Q(profile__skills__icontains=term)
        )
    users = users.distinct()
    if role in dict(UserProfile.Role.choices):
        users = users.filter(profile__role=role)
    if status == "active":
        users = users.filter(is_active=True)
    elif status == "inactive":
        users = users.filter(is_active=False)
    elif status == "never":
        users = users.filter(last_login__isnull=True)
    if level:
        users = users.filter(profile__academic_level=level)
    sort_map = {
        "name": ("last_name", "first_name", "username"),
        "last_login": ("-last_login",),
        "oldest": ("date_joined",),
    }
    if sort in sort_map:
        users = users.order_by(*sort_map[sort])
    group = (request.GET.get("group") or "").strip()
    if group.isdigit():
        users = users.filter(student_groups=group)
    fmt = request.GET.get("format")
    if fmt in ("xlsx", "pdf"):
        from .admin_center import _export_users

        parts = [f"« {q} »" if q else "", dict(UserProfile.Role.choices).get(role, ""),
                 {"active": "actifs", "inactive": "désactivés", "never": "jamais connectés"}.get(status, ""), level]
        return _export_users(request, users, fmt, ", ".join(p for p in parts if p) or "tous les utilisateurs")
    per_page = UserPreferences.for_user(request.user).admin_users_per_page
    paginator = Paginator(users, per_page if per_page in UserPreferences.PER_PAGE_CHOICES else 12)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "courses/admin/users.html",
        {
            "page": page,
            "users": page.object_list,
            "q": q,
            "role": role,
            "status": status,
            "level": level,
            "sort": sort,
            "roles": UserProfile.Role.choices,
            "levels": PROGRAM_GROUPS,
            "filter_qs": _querystring_without_page(request),
            "absent_ids": UserPreferences.absent_user_ids(),
            "group": group,
            "all_groups": StudentGroup.objects.filter(academic_year=StudentGroup.current_year()),
            "ai_enabled": llm_configured(),
            "program_choices": PROGRAM_CHOICES,
            "locked_ids": set(AccountLock.objects.filter(locked_until__gt=timezone.now()).values_list("user_id", flat=True)),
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
            name = user.get_full_name() or user.username
            audit(request, AuditLog.Action.USER_CREATE, f"Création du compte @{user.username} ({user.profile.get_role_display()})",
                  target=user, changes={k: [None, v] for k, v in user_snapshot(user).items() if v})
            if form.cleaned_data.get("send_invitation"):
                from .auth_views import send_account_invitation

                if send_account_invitation(request, user, invited_by=request.user):
                    messages.success(request, f"Utilisateur « {name} » créé — invitation envoyée à {user.email} 📧")
                else:
                    messages.warning(
                        request,
                        f"Utilisateur « {name} » créé, mais l’email n’a pas pu être envoyé. "
                        "Utilisez « Renvoyer l’invitation » depuis sa fiche.",
                    )
            else:
                messages.success(request, f"Utilisateur « {name} » créé.")
            return redirect("courses:admin_user_detail", pk=user.pk)
    else:
        form = AdminUserCreateForm(
            initial={"send_invitation": UserPreferences.for_user(request.user).admin_invite_by_default}
        )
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
    from .users_views import user_insights_context

    return render(
        request,
        "courses/admin/user_detail.html",
        {
            "edit_user": user,
            "profile": profile,
            "user_prefs": UserPreferences.objects.filter(user=user).first(),
            "invitation_pending": invitation_pending(user),
            "can_impersonate": can_impersonate(request.user, user),
            "user_groups": user.student_groups.all() if profile.role == UserProfile.Role.STUDENT else user.taught_groups.all(),
            "user_lock": AccountLock.objects.filter(user=user, locked_until__gt=timezone.now()).first(),
            "recent_audit": AuditLog.objects.filter(target=user)[:6],
            **user_insights_context(user),
        },
    )


@login_required
@admin_required
@require_POST
def admin_user_resend_invite(request, pk):
    from .auth_views import send_account_invitation

    user = get_object_or_404(get_user_model(), pk=pk)
    if not invitation_pending(user):
        messages.info(request, "Ce compte est déjà activé.")
    elif send_account_invitation(request, user, invited_by=request.user):
        audit(request, AuditLog.Action.INVITE, f"Invitation renvoyée à @{user.username}", target=user)
        messages.success(request, f"Invitation renvoyée à {user.email} 📧")
    else:
        messages.error(request, "L’email n’a pas pu être envoyé : vérifiez la configuration email.")
    return redirect("courses:admin_user_detail", pk=user.pk)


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
            before = user_snapshot(user)
            form.save()
            changes = audit_diff(before, user_snapshot(user))
            if form.cleaned_data.get("password"):
                changes["Mot de passe"] = ["••••", "modifié"]
            action = AuditLog.Action.ROLE_CHANGE if "Rôle" in changes else AuditLog.Action.USER_UPDATE
            audit(request, action, f"Modification du compte @{user.username}"
                  + (f" ({', '.join(changes)})" if changes else " (aucun changement)"), target=user, changes=changes)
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
    audit(request, AuditLog.Action.USER_DELETE, f"Suppression du compte @{user.username}", changes=user_snapshot(user))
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
    audit(request, AuditLog.Action.USER_ACTIVATE if user.is_active else AuditLog.Action.USER_DEACTIVATE,
          f"Compte @{user.username} {state}", target=user)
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


@login_required
@admin_required
@require_POST
def admin_users_ai_search(request):
    """Recherche d'utilisateurs en langage naturel → URL de la liste filtrée (JSON)."""
    from urllib.parse import urlencode

    from . import admin_ai

    query = (request.POST.get("query") or "").strip()
    if len(query) < 3:
        return JsonResponse({"error": "Décrivez les utilisateurs recherchés."}, status=400)
    groups = list(StudentGroup.objects.filter(academic_year=StudentGroup.current_year()).values_list("pk", "name"))
    result = admin_ai.parse_user_search(query, list(PROGRAM_CHOICES), groups)
    result["url"] = reverse("courses:admin_users") + ("?" + urlencode(result["params"]) if result["params"] else "")
    return JsonResponse(result)
