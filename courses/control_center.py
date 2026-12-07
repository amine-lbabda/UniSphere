"""
Academic Control Center : salles de classe, fiches étudiant et vestiaire des
enseignants. Tout est calculé à partir des données réelles (inscriptions,
documents ouverts, quiz réussis, séries rendues, affectations) ; aucune
valeur n'est inventée. Quand une donnée manque, la fiche le dit.
"""

from django.contrib.auth import get_user_model
from django.db.models import Count, Max, Q
from django.utils import timezone

from .models import (
    Certificate,
    Course,
    Enrollment,
    ExerciseSeries,
    ExerciseSubmission,
    Quiz,
    QuizAttempt,
    ResourceView,
    TeacherProgramAssignment,
    UserProfile,
)
from .programs import DEPARTMENT_DEFS, LEVEL_TO_DEPARTMENT, PROGRAM_LABELS
from .student_desk import _day_label

User = get_user_model()


def initials(user):
    first = (user.first_name or "").strip()[:1]
    last = (user.last_name or "").strip()[:1]
    return (first + last).upper() or (user.username or "?")[:2].upper()


def dept_slot_for_level(code):
    slug = LEVEL_TO_DEPARTMENT.get(code or "", "")
    for i, d in enumerate(DEPARTMENT_DEFS):
        if d["slug"] == slug:
            return i
    return 0


def _ago(dt):
    return _day_label(dt, timezone.now()) if dt else ""


# ─── Classes ────────────────────────────────────────────────


def class_overview():
    """Toutes les classes officielles, par département, avec leurs vrais effectifs."""
    students = dict(
        UserProfile.objects.filter(role=UserProfile.Role.STUDENT)
        .values("academic_level").annotate(n=Count("id")).values_list("academic_level", "n")
    )
    modules = {
        row["level"]: row
        for row in Course.objects.values("level").annotate(
            total=Count("id"),
            published=Count("id", filter=Q(status=Course.Status.PUBLISHED, is_visible=True)),
        )
    }
    teachers = {}
    for a in TeacherProgramAssignment.objects.select_related("teacher").order_by(
        "teacher__last_name", "teacher__first_name"
    ):
        teachers.setdefault(a.program_code, []).append(a.teacher)
    # Modules dont l'enseignant n'est pas (ou plus) affecté à la classe
    orphan = {}
    for c in Course.objects.exclude(instructor__isnull=True).values("level", "instructor"):
        assigned = {t.pk for t in teachers.get(c["level"], [])}
        if c["instructor"] not in assigned:
            orphan[c["level"]] = orphan.get(c["level"], 0) + 1

    departments = []
    for slot, d in enumerate(DEPARTMENT_DEFS):
        classes = []
        for code in d["levels"]:
            m = modules.get(code, {})
            ts = teachers.get(code, [])
            warnings = []
            if not ts:
                warnings.append("Aucun enseignant affecté")
            if orphan.get(code):
                n = orphan[code]
                warnings.append(f"{n} module{'s' if n > 1 else ''} sans enseignant affecté")
            classes.append({
                "code": code,
                "label": PROGRAM_LABELS.get(code, code),
                "student_count": students.get(code, 0),
                "module_count": m.get("total", 0),
                "published_count": m.get("published", 0),
                "teachers": ts,
                "warnings": warnings,
            })
        departments.append({
            "slug": d["slug"], "name": d["name"], "slot": slot, "classes": classes,
            "student_count": sum(c["student_count"] for c in classes),
        })
    return departments


def classroom(code, *, teacher=None, include_private=True):
    """
    Une salle de classe : les étudiants (une table chacun) et, au bureau,
    les enseignants affectés. Vue enseignant (teacher=…) : seulement ses
    modules et les étudiants qui y sont inscrits.
    """
    from .views import _module_progress

    courses = Course.objects.filter(level=code).select_related("instructor", "category")
    if teacher is not None:
        courses = courses.filter(instructor=teacher)
    courses = list(courses.prefetch_related("quizzes").order_by("code"))

    if teacher is not None:
        ids = Enrollment.objects.filter(course__in=courses).values("student").distinct()
        students = User.objects.filter(pk__in=ids)
    else:
        students = User.objects.filter(
            profile__role=UserProfile.Role.STUDENT, profile__academic_level=code
        )
    students = list(
        students.select_related("profile").order_by("last_name", "first_name", "username")
    )

    cards = [
        student_card(s, courses, progress_fn=_module_progress, include_private=include_private)
        for s in students
    ]
    teachers = [
        a.teacher
        for a in TeacherProgramAssignment.objects.filter(program_code=code)
        .select_related("teacher", "teacher__profile")
        .order_by("teacher__last_name", "teacher__first_name")
    ]
    measured = [c["average"] for c in cards if c["average"] is not None]
    return {
        "code": code,
        "label": PROGRAM_LABELS.get(code, code),
        "slot": dept_slot_for_level(code),
        "courses": courses,
        "published_count": sum(1 for c in courses if c.is_student_accessible),
        "students": cards,
        "teachers": teachers,
        "class_average": round(sum(measured) / len(measured)) if measured else None,
        "active_count": sum(1 for c in cards if c["last_activity"]),
    }


# ─── Fiche étudiant ─────────────────────────────────────────


def student_card(student, courses, *, progress_fn=None, include_private=True):
    """Tout ce qui concerne un étudiant dans les modules donnés."""
    if progress_fn is None:
        from .views import _module_progress as progress_fn

    profile = getattr(student, "profile", None)
    enrolled_ids = set(
        Enrollment.objects.filter(student=student, course__in=courses).values_list("course_id", flat=True)
    )
    modules = []
    for course in courses:
        if course.pk not in enrolled_ids:
            continue
        p = progress_fn(student, course, list(course.quizzes.all()))
        modules.append({
            "course": course,
            "percent": p["percent"],
            "measurable": p["measurable"],
            "label": p["label"],
            "detail": (
                f"{p['resources_opened']}/{p['resource_count']} documents · "
                f"{p['quizzes_passed']}/{p['quiz_count']} quiz · "
                f"{p['series_done']}/{p['series_count']} séries"
            ),
        })
    measured = [m["percent"] for m in modules if m["measurable"]]
    average = round(sum(measured) / len(measured)) if measured else None

    course_ids = [c.pk for c in courses]
    attempts = QuizAttempt.objects.filter(student=student, quiz__course_id__in=course_ids, quiz__is_practice=False)
    passed = attempts.filter(passed=True).values("quiz").distinct().count()
    subs = ExerciseSubmission.objects.filter(
        student=student, series__course_id__in=course_ids,
        status__in=[ExerciseSubmission.Status.SUBMITTED, ExerciseSubmission.Status.GRADED],
    ).count()
    certificates = list(
        Certificate.objects.filter(student=student, course_id__in=course_ids).select_related("course")
    )

    last = [
        (attempts.aggregate(m=Max("completed_at"))["m"], "a passé un quiz"),
        (
            ExerciseSubmission.objects.filter(student=student, series__course_id__in=course_ids)
            .aggregate(m=Max("submitted_at"))["m"],
            "a rendu une série",
        ),
        (
            ResourceView.objects.filter(student=student, resource__course_id__in=course_ids)
            .aggregate(m=Max("last_opened_at"))["m"],
            "a ouvert un document",
        ),
    ]
    last = [x for x in last if x[0]]
    last_activity = max(last, key=lambda x: x[0]) if last else None

    if not modules:
        state = "empty"
    elif average is None:
        state = "none"
    elif average >= 100:
        state = "done"
    elif last_activity:
        state = "active"
    else:
        state = "idle"

    return {
        "user": student,
        "pk": student.pk,
        "name": student.get_full_name() or student.username,
        "initials": initials(student),
        "photo_url": profile.photo_url if profile and profile.photo else "",
        "matricule": getattr(profile, "student_id", "") or "",
        # Compétences et centres d'intérêt déclarés dans le profil (gestion des utilisateurs)
        "skills": [s.strip() for s in (getattr(profile, "skills", "") or "").split(",") if s.strip()],
        "interests": [s.strip() for s in (getattr(profile, "interests", "") or "").split(",") if s.strip()],
        "class_code": getattr(profile, "academic_level", "") or "",
        "email": student.email if include_private else "",
        "phone": (getattr(profile, "phone", "") or "") if include_private else "",
        "is_active": student.is_active,
        "last_login": student.last_login if include_private else None,
        "last_login_label": _ago(student.last_login) if include_private else "",
        "modules": modules,
        "average": average,
        "quizzes_passed": passed,
        "attempt_count": attempts.count(),
        "series_done": subs,
        "certificates": certificates,
        "last_activity": (
            {"when": last_activity[0], "label": _ago(last_activity[0]), "what": last_activity[1]}
            if last_activity else None
        ),
        "state": state,
    }


# ─── Vestiaire des enseignants ──────────────────────────────


def professional_profile(profile):
    """Profil professionnel saisi dans la gestion des utilisateurs (vide si rien n'est renseigné)."""
    if not profile:
        return {}
    data = {
        "grade": profile.get_grade_display() if profile.grade else "",
        "department": profile.get_department_display() if profile.department else "",
        "specialties": [s.strip() for s in (profile.specialties or "").split(",") if s.strip()],
        "office": profile.office or "",
        "office_hours": profile.office_hours or "",
        "bio": profile.bio or "",
        "phone": profile.phone or "",
    }
    return data if any(data.values()) else {}


def teacher_card(teacher):
    """Tout ce qui concerne un enseignant : classes, modules, étudiants, travail en attente."""
    profile = getattr(teacher, "profile", None)
    codes = list(
        TeacherProgramAssignment.objects.filter(teacher=teacher)
        .order_by("program_code").values_list("program_code", flat=True)
    )
    courses = list(
        Course.objects.filter(instructor=teacher)
        .select_related("category")
        .annotate(
            student_count=Count("enrollments", distinct=True),
            chapter_count=Count("chapters", distinct=True),
        )
        .order_by("level", "code")
    )
    reached = (
        Enrollment.objects.filter(course__instructor=teacher).values("student").distinct().count()
    )
    to_grade = ExerciseSubmission.objects.filter(
        series__course__instructor=teacher, status=ExerciseSubmission.Status.SUBMITTED
    ).count()
    official_quizzes = Quiz.objects.filter(course__instructor=teacher, is_practice=False).count()
    outside = sorted({c.level for c in courses if c.level not in codes})

    # Couleur du badge : département où l'enseignant a le plus de classes
    slots = [dept_slot_for_level(c) for c in codes]
    slot = max(set(slots), key=slots.count) if slots else None
    depts = sorted({DEPARTMENT_DEFS[s]["slug"] for s in slots})

    return {
        "user": teacher,
        "pk": teacher.pk,
        "name": teacher.get_full_name() or teacher.username,
        "initials": initials(teacher),
        "photo_url": profile.photo_url if profile and profile.photo else "",
        "email": teacher.email,
        "phone": getattr(profile, "phone", "") or "",
        "is_active": teacher.is_active,
        "last_login": teacher.last_login,
        "last_login_label": _ago(teacher.last_login),
        "date_joined": teacher.date_joined,
        "classes": [{"code": c, "label": PROGRAM_LABELS.get(c, c)} for c in codes],
        "outside_classes": outside,
        "courses": courses,
        "published_count": sum(1 for c in courses if c.is_student_accessible),
        "draft_count": sum(1 for c in courses if c.status == Course.Status.DRAFT),
        "students_reached": reached,
        "to_grade": to_grade,
        "quiz_count": official_quizzes,
        "pro": professional_profile(profile),
        "slot": slot,
        "departments": depts,
    }


def teacher_locker_room():
    teachers = (
        User.objects.filter(profile__role=UserProfile.Role.TEACHER)
        .select_related("profile")
        .order_by("last_name", "first_name", "username")
    )
    return [teacher_card(t) for t in teachers]



# ─── Vestiaire côté étudiant ────────────────────────────────


def student_teachers(student):
    """
    Les enseignants d'un étudiant : ceux de ses modules (inscriptions et modules
    publiés de sa classe) et ceux affectés à sa classe. Fiche publique uniquement :
    nom, statut, département, modules, contact institutionnel ; ni téléphone,
    ni activité de connexion, ni travail interne de l'enseignant.
    """
    from .views import _module_progress

    profile = getattr(student, "profile", None)
    level = getattr(profile, "academic_level", "") or ""
    enrolled_ids = set(Enrollment.objects.filter(student=student).values_list("course_id", flat=True))
    courses = list(
        Course.objects.filter(status=Course.Status.PUBLISHED, is_visible=True, instructor__isnull=False)
        .filter(Q(pk__in=enrolled_ids) | Q(level=level))
        .select_related("instructor", "instructor__profile", "category")
        .annotate(chapter_count=Count("chapters", distinct=True))
        .order_by("code")
    )
    assigned = set(
        TeacherProgramAssignment.objects.filter(program_code=level).values_list("teacher_id", flat=True)
    ) if level else set()

    teachers = {}
    for c in courses:
        teachers.setdefault(c.instructor_id, {"user": c.instructor, "courses": []})["courses"].append(c)
    for t in User.objects.filter(pk__in=assigned - set(teachers)).select_related("profile"):
        teachers[t.pk] = {"user": t, "courses": []}

    now = timezone.now()
    all_ids = [c.pk for c in courses]
    next_quiz = {}
    for q in Quiz.objects.filter(course_id__in=all_ids, is_published=True, is_practice=False,
                                 due_date__gte=now).order_by("due_date"):
        next_quiz.setdefault(q.course_id, q)
    next_series = {}
    for s in ExerciseSeries.objects.filter(course_id__in=all_ids, is_published=True,
                                           due_date__gte=now).order_by("due_date"):
        next_series.setdefault(s.course_id, s)
    codes_by_teacher = {}
    for tid, code in TeacherProgramAssignment.objects.filter(teacher_id__in=teachers).values_list(
        "teacher_id", "program_code"
    ):
        codes_by_teacher.setdefault(tid, []).append(code)

    coats = []
    for tid, entry in teachers.items():
        t = entry["user"]
        tprofile = getattr(t, "profile", None)
        modules = []
        for c in entry["courses"]:
            enrolled = c.pk in enrolled_ids
            p = _module_progress(student, c) if enrolled else None
            modules.append({
                "course": c,
                "enrolled": enrolled,
                "progress": p,
                "url": c.get_absolute_url(),
            })
        deadlines = []
        for c in entry["courses"]:
            for item, kind in ((next_quiz.get(c.pk), "Quiz"), (next_series.get(c.pk), "Série")):
                if item:
                    deadlines.append({"kind": kind, "title": item.title, "course": c.code,
                                      "due": item.due_date, "label": _day_label(item.due_date, now)})
        deadlines.sort(key=lambda d: d["due"])
        codes = codes_by_teacher.get(tid, [])
        slots = [dept_slot_for_level(code) for code in codes] or [dept_slot_for_level(c.level) for c in entry["courses"]]
        slot = max(set(slots), key=slots.count) if slots else None
        departments = sorted({DEPARTMENT_DEFS[s]["name"] for s in slots})
        coats.append({
            "pk": t.pk,
            "name": t.get_full_name() or t.username,
            "first_name": t.first_name,
            "last_name": t.last_name,
            "initials": initials(t),
            "photo_url": tprofile.photo_url if tprofile and tprofile.photo else "",
            "status": tprofile.get_role_display() if tprofile else "Enseignant",
            "email": t.email,
            "in_my_class": tid in assigned,
            "modules": modules,
            "followed": sum(1 for m in modules if m["enrolled"]),
            "next_deadline": deadlines[0] if deadlines else None,
            "slot": slot,
            "departments": departments,
            "pro": professional_profile(tprofile),
        })
    coats.sort(key=lambda c: (-len(c["modules"]), c["last_name"].lower(), c["name"].lower()))
    return {"coats": coats, "level": level, "level_label": PROGRAM_LABELS.get(level, level)}


# ─── Salle de contrôle (vue d'ensemble admin) ───────────────


def _active_student_ids(since):
    """Étudiants ayant une activité réelle depuis `since` (quiz, rendu, document)."""
    ids = set(QuizAttempt.objects.filter(completed_at__gte=since).values_list("student", flat=True))
    ids |= set(
        ExerciseSubmission.objects.filter(submitted_at__gte=since).values_list("student", flat=True)
    )
    ids |= set(ResourceView.objects.filter(last_opened_at__gte=since).values_list("student", flat=True))
    return ids


def campus_buildings(departments=None):
    """
    Un bâtiment par département, une fenêtre par classe. Une fenêtre est
    allumée si au moins un étudiant de la classe a été actif ces 7 derniers jours.
    """
    if departments is None:
        departments = class_overview()
    active = _active_student_ids(timezone.now() - timezone.timedelta(days=7))
    by_class = {}
    for pk, level in UserProfile.objects.filter(
        role=UserProfile.Role.STUDENT, user_id__in=active
    ).values_list("user_id", "academic_level"):
        by_class[level] = by_class.get(level, 0) + 1
    for d in departments:
        lit = 0
        for c in d["classes"]:
            c["active_week"] = by_class.get(c["code"], 0)
            if not c["student_count"]:
                c["window"] = "empty"
            elif c["active_week"]:
                c["window"] = "lit"
                lit += 1
            else:
                c["window"] = "dim"
        d["lit"] = lit
        d["active_week"] = sum(c["active_week"] for c in d["classes"])
        d["published"] = sum(c["published_count"] for c in d["classes"])
    return departments


def activity_pulse(days=14):
    """Activité réelle par jour : quiz passés, séries rendues, premiers documents ouverts."""
    from django.db.models.functions import TruncDate

    today = timezone.localdate()
    start = today - timezone.timedelta(days=days - 1)
    since = timezone.make_aware(timezone.datetime.combine(start, timezone.datetime.min.time()))

    def per_day(qs, field):
        return dict(
            qs.filter(**{f"{field}__gte": since})
            .annotate(d=TruncDate(field)).values("d").annotate(n=Count("id")).values_list("d", "n")
        )

    quiz = per_day(QuizAttempt.objects.filter(quiz__is_practice=False), "completed_at")
    subs = per_day(ExerciseSubmission.objects.exclude(submitted_at__isnull=True), "submitted_at")
    docs = per_day(ResourceView.objects.all(), "first_opened_at")
    out = []
    for i in range(days):
        day = start + timezone.timedelta(days=i)
        q, s, r = quiz.get(day, 0), subs.get(day, 0), docs.get(day, 0)
        out.append({"day": day, "quiz": q, "series": s, "docs": r, "total": q + s + r})
    peak = max((d["total"] for d in out), default=0)
    for d in out:
        d["height"] = round(d["total"] * 100 / peak) if peak else 0
    return {"days": out, "peak": peak, "total": sum(d["total"] for d in out)}


def control_attention(departments):
    """Ce qui demande une décision de l'administration (données réelles uniquement)."""
    from django.urls import reverse

    items = []
    no_teacher = [c["code"] for d in departments for c in d["classes"] if not c["teachers"]]
    if no_teacher:
        n = len(no_teacher)
        items.append({
            "icon": "users", "tone": "warn",
            "title": f"{n} classe{'s' if n > 1 else ''} sans enseignant affecté",
            "detail": ", ".join(no_teacher[:6]) + ("…" if n > 6 else ""),
            "url": reverse("courses:admin_class_detail", args=[no_teacher[0]]),
        })
    orphan = [c for d in departments for c in d["classes"] if any("sans enseignant affecté" in w for w in c["warnings"])]
    if orphan:
        items.append({
            "icon": "books", "tone": "warn",
            "title": f"Modules hors affectation dans {len(orphan)} classe{'s' if len(orphan) > 1 else ''}",
            "detail": "L’enseignant du module n’est pas affecté à sa classe : " + ", ".join(c["code"] for c in orphan[:6]),
            "url": reverse("courses:admin_class_detail", args=[orphan[0]["code"]]),
        })
    drafts = Course.objects.filter(status=Course.Status.DRAFT).count()
    if drafts:
        items.append({
            "icon": "edit", "tone": "info",
            "title": f"{drafts} module{'s' if drafts > 1 else ''} en brouillon",
            "detail": "Invisibles pour les étudiants tant qu’ils ne sont pas publiés",
            "url": reverse("courses:admin_courses") + "?status=draft",
        })
    empty_quiz = Quiz.objects.filter(is_practice=False).annotate(n=Count("questions")).filter(n=0).count()
    if empty_quiz:
        items.append({
            "icon": "quiz", "tone": "warn",
            "title": f"{empty_quiz} quiz officiel{'s' if empty_quiz > 1 else ''} sans question",
            "detail": "Un quiz vide ne peut pas être passé",
            "url": reverse("courses:admin_quizzes"),
        })
    week_ago = timezone.now() - timezone.timedelta(days=7)
    late = ExerciseSubmission.objects.filter(
        status=ExerciseSubmission.Status.SUBMITTED, submitted_at__lt=week_ago
    ).count()
    if late:
        items.append({
            "icon": "exercise", "tone": "warn",
            "title": f"{late} rendu{'s' if late > 1 else ''} en attente depuis plus de 7 jours",
            "detail": "Visibles dans le vestiaire, sur la fiche de chaque enseignant",
            "url": reverse("courses:admin_teacher_lockers"),
        })
    inactive = User.objects.filter(is_active=False).count()
    if inactive:
        items.append({
            "icon": "user", "tone": "info",
            "title": f"{inactive} compte{'s' if inactive > 1 else ''} désactivé{'s' if inactive > 1 else ''}",
            "detail": "Ces utilisateurs ne peuvent plus se connecter",
            "url": reverse("courses:admin_users") + "?statut=inactif",
        })
    return items
