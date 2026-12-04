"""
Digital Student Desk — relevé de notes et chemin vers les certificats.
Uniquement à partir des tentatives, rendus et certificats enregistrés :
aucun score ni aucune progression n'est estimé.
"""

from django.urls import reverse
from django.utils import timezone

from .models import (
    Certificate,
    Enrollment,
    ExerciseSeries,
    ExerciseSubmission,
    Quiz,
    QuizAttempt,
)
from .student_desk import _day_label


def _quiz_line(quiz, attempts, now):
    attempts = sorted(attempts, key=lambda a: a.completed_at)
    best = max(attempts, key=lambda a: a.score) if attempts else None
    last = attempts[-1] if attempts else None
    passed = any(a.passed for a in attempts)
    if passed:
        state, label = "passed", "Réussi"
    elif attempts:
        state, label = "failed", "À retenter"
    elif quiz.due_date and quiz.due_date < now:
        state, label = "missed", "Échéance passée"
    else:
        state, label = "todo", "À passer"
    return {
        "kind": "quiz",
        "obj": quiz,
        "practice": quiz.is_practice,
        "state": state,
        "state_label": label,
        "best": round(best.score) if best else None,
        "count": len(attempts),
        "trail": [
            {"score": round(a.score), "passed": a.passed, "when": a.completed_at,
             "url": reverse("courses:front_quiz_result", args=[quiz.pk, a.pk])}
            for a in attempts[-8:]
        ],
        "last_url": reverse("courses:front_quiz_result", args=[quiz.pk, last.pk]) if last else "",
        "take_url": reverse("courses:front_quiz_take", args=[quiz.pk]),
        "due_label": _day_label(quiz.due_date, now) if quiz.due_date else "",
    }


def _series_line(series, sub, now):
    S = ExerciseSubmission.Status
    status = sub.status if sub else ""
    if status == S.GRADED:
        state, label = "graded", "Corrigée"
    elif status == S.SUBMITTED:
        state, label = "submitted", "En correction"
    elif status == S.RETURNED:
        state, label = "returned", "À retravailler"
    elif series.due_date and series.due_date < now:
        state, label = "missed", "Échéance passée"
    elif status == S.DRAFT:
        state, label = "draft", "Brouillon"
    else:
        state, label = "todo", "À rendre"
    graded = state == "graded" and sub.score is not None
    return {
        "kind": "series",
        "obj": series,
        "state": state,
        "state_label": label,
        "score": sub.score if graded else None,
        "max": series.max_score,
        "percent": round(sub.score * 100 / series.max_score) if graded and series.max_score else None,
        "feedback": (sub.teacher_feedback or "") if sub else "",
        "graded_at": sub.graded_at if sub else None,
        "submitted_at": sub.submitted_at if sub else None,
        "url": reverse("courses:student_series_detail", args=[series.pk]),
        "due_label": _day_label(series.due_date, now) if series.due_date else "",
    }


def results_record(user):
    """Relevé par module : quiz (avec l'historique des tentatives) et séries (avec la note)."""
    now = timezone.now()
    enrollments = list(
        Enrollment.objects.filter(student=user).select_related("course", "course__category")
        .order_by("course__code")
    )
    courses = {e.course_id: e.course for e in enrollments}
    attempts = list(
        QuizAttempt.objects.filter(student=user).select_related("quiz", "quiz__course")
    )
    for a in attempts:
        courses.setdefault(a.quiz.course_id, a.quiz.course)
    by_quiz = {}
    for a in attempts:
        by_quiz.setdefault(a.quiz_id, []).append(a)
    subs = {
        s.series_id: s
        for s in ExerciseSubmission.objects.filter(student=user).select_related("series")
    }
    certs = {c.course_id: c for c in Certificate.objects.filter(student=user)}

    modules = []
    for course in sorted(courses.values(), key=lambda c: c.code):
        quizzes = list(
            Quiz.objects.filter(course=course, is_published=True, is_practice=False).order_by("order", "id")
        )
        attempted_extra = [
            a.quiz for a in attempts
            if a.quiz.course_id == course.pk and a.quiz_id not in {q.pk for q in quizzes}
        ]
        practice = list({q.pk: q for q in attempted_extra}.values())
        series = list(
            ExerciseSeries.objects.filter(course=course, is_published=True).order_by("order", "id")
        )
        quiz_lines = [_quiz_line(q, by_quiz.get(q.pk, []), now) for q in quizzes]
        practice_lines = [_quiz_line(q, by_quiz.get(q.pk, []), now) for q in practice]
        series_lines = [_series_line(s, subs.get(s.pk), now) for s in series]
        if not (quiz_lines or series_lines or practice_lines):
            continue
        graded = [s for s in series_lines if s["percent"] is not None]
        bests = [q["best"] for q in quiz_lines if q["best"] is not None]
        modules.append({
            "course": course,
            "quizzes": quiz_lines,
            "practice": practice_lines,
            "series": series_lines,
            "quiz_passed": sum(1 for q in quiz_lines if q["state"] == "passed"),
            "series_done": sum(1 for s in series_lines if s["state"] in ("graded", "submitted")),
            "best_avg": round(sum(bests) / len(bests)) if bests else None,
            "series_avg": round(sum(s["percent"] for s in graded) / len(graded)) if graded else None,
            "certificate": certs.get(course.pk),
            "has_activity": any(q["count"] for q in quiz_lines + practice_lines)
                            or any(s["state"] not in ("todo", "missed") for s in series_lines),
        })

    official = [q for m in modules for q in m["quizzes"]]
    graded = [s for m in modules for s in m["series"] if s["percent"] is not None]
    bests = [q["best"] for q in official if q["best"] is not None]
    history = sorted(
        [
            {"when": a.completed_at, "kind": "quiz", "title": a.quiz.title, "course": a.quiz.course.code,
             "detail": f"{round(a.score)} %", "ok": a.passed, "practice": a.quiz.is_practice,
             "url": reverse("courses:front_quiz_result", args=[a.quiz_id, a.pk])}
            for a in attempts
        ] + [
            {"when": s.graded_at or s.submitted_at, "kind": "series", "title": s.series.title,
             "course": courses[s.series.course_id].code if s.series.course_id in courses else "",
             "detail": (f"{s.score:g}/{s.series.max_score}" if s.status == ExerciseSubmission.Status.GRADED and s.score is not None
                        else s.get_status_display().lower()),
             "ok": s.status != ExerciseSubmission.Status.RETURNED, "practice": False,
             "url": reverse("courses:student_series_detail", args=[s.series_id])}
            for s in subs.values() if (s.graded_at or s.submitted_at)
        ],
        key=lambda e: e["when"], reverse=True,
    )[:12]
    for e in history:
        e["when_label"] = _day_label(e["when"], now)

    return {
        "modules": modules,
        "summary": {
            "quiz_passed": sum(1 for q in official if q["state"] == "passed"),
            "quiz_total": len(official),
            "quiz_attempted": sum(1 for q in official if q["count"]),
            "best_avg": round(sum(bests) / len(bests)) if bests else None,
            "series_graded": len(graded),
            "series_avg": round(sum(s["percent"] for s in graded) / len(graded)) if graded else None,
            "to_retry": sum(1 for q in official if q["state"] == "failed"),
            "certificates": len(certs),
        },
        "history": history,
    }


def certificate_paths(user):
    """
    Pour chaque module suivi : certificat obtenu, ou ce qu'il reste réellement
    à accomplir (documents, quiz, séries) selon la règle de délivrance.
    """
    from .views import _module_progress

    certs = {c.course_id: c for c in Certificate.objects.filter(student=user).select_related("course")}
    paths = []
    for e in Enrollment.objects.filter(student=user).select_related("course", "course__category").order_by("course__code"):
        course = e.course
        if not course.is_student_accessible:
            continue
        p = _module_progress(user, course)
        if course.pk in certs:
            continue
        if not p["assessed"]:
            paths.append({"course": course, "state": "none", "progress": p, "missing": []})
            continue
        missing = []
        docs = p["resource_count"] - p["resources_opened"]
        quiz = p["quiz_count"] - p["quizzes_passed"]
        series = p["series_count"] - p["series_done"]
        if quiz > 0:
            missing.append(f"{quiz} quiz à réussir")
        if series > 0:
            missing.append(f"{series} série{'s' if series > 1 else ''} à rendre")
        if docs > 0:
            missing.append(f"{docs} document{'s' if docs > 1 else ''} à ouvrir")
        paths.append({
            "course": course, "state": "started" if p["items_done"] else "todo",
            "progress": p, "missing": missing,
        })
    paths.sort(key=lambda x: (x["state"] == "none", -x["progress"]["percent"]))
    return list(certs.values()), paths
