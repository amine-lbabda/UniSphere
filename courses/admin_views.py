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
    ExerciseSubmission,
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
from .admin_tools import audit, can_impersonate, user_snapshot
from .admin_tools import diff as audit_diff
from .auth_views import invitation_pending
from .models import AccountLock, AuditLog, StudentGroup
from .programs import PROGRAM_CHOICES, PROGRAM_LABELS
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
    """Salle de contrôle du campus : bâtiments, pouls d'activité, décisions à prendre."""
    from .control_center import (
        _active_student_ids,
        activity_pulse,
        campus_buildings,
        class_overview,
        control_attention,
    )

    User = get_user_model()
    departments = campus_buildings(class_overview())
    week_ago = timezone.now() - timedelta(days=7)
    active_ids = _active_student_ids(week_ago)
    students = UserProfile.objects.filter(role=UserProfile.Role.STUDENT)
    teachers = UserProfile.objects.filter(role=UserProfile.Role.TEACHER)
    teachers_with_class = (
        TeacherProgramAssignment.objects.values("teacher").distinct().count()
    )
    kpi = {
        "students": students.count(),
        "students_active": students.filter(user_id__in=active_ids).count(),
        "teachers": teachers.count(),
        "teachers_with_class": teachers_with_class,
        "courses": Course.objects.count(),
        "published": Course.objects.filter(
            status=Course.Status.PUBLISHED, is_visible=True
        ).count(),
        "to_grade": ExerciseSubmission.objects.filter(
            status=ExerciseSubmission.Status.SUBMITTED
        ).count(),
    }
    hour = timezone.localtime().hour
    greeting = "Bonjour" if hour < 12 else ("Bon après-midi" if hour < 18 else "Bonsoir")
    recent_users = User.objects.select_related("profile").order_by("-date_joined")[:5]
    recent_courses = (
        Course.objects.select_related("instructor", "category").order_by("-updated_at")[:5]
    )
    # Comptes et connexions (gestion des utilisateurs) : rôles + connexions sur 14 jours
    from .models import LoginHistory

    today = timezone.localdate()
    login_days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    login_counts = [
        LoginHistory.objects.filter(event=LoginHistory.Event.LOGIN, created_at__date=d).count()
        for d in login_days
    ]
    accounts = {
        "logins_today": login_counts[-1],
        "active_7d": User.objects.filter(last_login__gte=week_ago).count(),
    }
    chart_roles = _chart({
        "labels": ["Étudiants", "Enseignants", "Admins"],
        "data": [
            kpi["students"],
            kpi["teachers"],
            UserProfile.objects.filter(role=UserProfile.Role.ADMIN).count(),
        ],
    })
    chart_logins = _chart({"labels": [d.strftime("%d/%m") for d in login_days], "data": login_counts})
    return render(
        request,
        "courses/admin/dashboard.html",
        {
            "accounts": accounts,
            "chart_roles": chart_roles,
            "chart_logins": chart_logins,
            "greeting": greeting,
            "departments": departments,
            "kpi": kpi,
            "pulse": activity_pulse(14),
            "attention_items": control_attention(departments),
            "recent_users": recent_users,
            "recent_courses": recent_courses,
        },
    )


@login_required
@admin_required
def admin_users(request):
    """Liste des utilisateurs — Read + recherche / filtres."""
    User = get_user_model()
    users = User.objects.select_related("profile").prefetch_related("program_assignments").order_by("-date_joined")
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
    assigned = set(
        TeacherProgramAssignment.objects.filter(teacher=user).values_list(
            "program_code", flat=True
        )
    )
    from .users_views import user_insights_context

    return render(
        request,
        "courses/admin/user_detail.html",
        {
            "edit_user": user,
            "profile": profile,
            "program_choices": PROGRAM_CHOICES,
            "assigned_programs": assigned,
            "program_labels": PROGRAM_LABELS,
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
    """Tous les modules, rangés par département puis par classe, avec filtres serveur."""
    from .programs import DEPARTMENT_DEFS
    from .templatetags.unisphere import dept_slot

    base = Course.objects.select_related("instructor", "category").annotate(
        student_count=Count("enrollments", distinct=True),
        quiz_count=Count("quizzes", filter=Q(quizzes__is_practice=False), distinct=True),
        res_count=Count("resources", distinct=True),
        chapter_count=Count("chapters", distinct=True),
    )
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip()
    level = (request.GET.get("classe") or "").strip()
    courses = base
    if q:
        courses = courses.filter(
            Q(code__icontains=q) | Q(title__icontains=q)
            | Q(instructor__first_name__icontains=q) | Q(instructor__last_name__icontains=q)
            | Q(instructor__username__icontains=q)
        )
    if status in dict(Course.Status.choices):
        courses = courses.filter(status=status)
    if level in PROGRAM_LABELS:
        courses = courses.filter(level=level)
    assigned = set(TeacherProgramAssignment.objects.values_list("teacher_id", "program_code"))
    by_level = {}
    for c in courses.order_by("code"):
        c.off_assignment = bool(c.instructor_id) and (c.instructor_id, c.level) not in assigned
        by_level.setdefault(c.level, []).append(c)
    groups = []
    for slot, d in enumerate(DEPARTMENT_DEFS):
        classes = [
            {"code": code, "label": PROGRAM_LABELS.get(code, code), "courses": by_level[code]}
            for code in d["levels"] if code in by_level
        ]
        if classes:
            groups.append({"name": d["name"], "slot": slot, "classes": classes})
    counts = {s: base.filter(status=s).count() for s, _ in Course.Status.choices}
    return render(
        request,
        "courses/admin/courses.html",
        {
            "groups": groups,
            "shown": sum(len(v) for v in by_level.values()),
            "total": base.count(),
            "counts": counts,
            "status_choices": Course.Status.choices,
            "program_groups": PROGRAM_GROUPS,
            "q": q,
            "status": status,
            "level": level,
        },
    )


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
    nxt = request.POST.get("next") or ""
    if nxt.startswith(reverse("courses:admin_courses")):
        return redirect(nxt)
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
        "courses/admin/teacher_lockers.html",
        {
            "coats": coats,
            "departments": [{"slug": d["slug"], "name": d["name"], "slot": i} for i, d in enumerate(DEPARTMENT_DEFS)],
            "to_grade": sum(c["to_grade"] for c in coats),
            "unassigned": sum(1 for c in coats if not c["classes"]),
        },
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
