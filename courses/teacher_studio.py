"""
Academic Studio : la journée de l'enseignant, à partir des seules données
réelles de ses modules (rendus, quiz, échéances, activité des étudiants).
"""

from datetime import timedelta

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from .models import (
    Course,
    Enrollment,
    ExerciseSeries,
    ExerciseSubmission,
    Quiz,
    QuizAttempt,
    Resource,
    teacher_assigned_program_codes,
)
from .programs import PROGRAM_LABELS
from .student_desk import _day_label
from .templatetags.unisphere import dept_slot


def class_cards(user):
    """Dossiers de classe : uniquement les classes affectées par l'administration."""
    base = (
        Course.objects.filter(instructor=user)
        .select_related("category")
        .annotate(
            res_count=Count("resources", distinct=True),
            quiz_count=Count("quizzes", distinct=True),
            student_count=Count("enrollments", distinct=True),
            chapter_count=Count("chapters", distinct=True),
        )
    )
    cards = []
    for code in teacher_assigned_program_codes(user):
        courses = list(base.filter(level=code).order_by("code"))
        students = (
            Enrollment.objects.filter(course__instructor=user, course__level=code)
            .values("student").distinct().count()
        )
        cards.append({
            "code": code,
            "label": PROGRAM_LABELS.get(code, code),
            "course_count": len(courses),
            "student_count": students,
            "chapter_count": sum(c.chapter_count for c in courses),
            "published_count": sum(1 for c in courses if c.is_student_accessible),
            "draft_count": sum(1 for c in courses if c.status == Course.Status.DRAFT),
            "resource_count": sum(c.res_count for c in courses),
            "readiness": (
                round(sum(c.readiness_score() for c in courses) / len(courses)) if courses else None
            ),
            "spines": [dept_slot(c) for c in courses],
        })
    return cards


def submissions_to_grade(user, limit=6):
    qs = (
        ExerciseSubmission.objects.filter(
            series__course__instructor=user, status=ExerciseSubmission.Status.SUBMITTED
        )
        .select_related("student", "series", "series__course")
        .order_by("submitted_at")
    )
    return qs.count(), [
        {
            "title": f"{s.student.get_full_name() or s.student.username} · {s.series.title}",
            "detail": f"{s.series.course.code} · rendu {_day_label(s.submitted_at, timezone.now()) if s.submitted_at else ''}".strip(),
            "url": reverse("courses:back_submission_grade", args=[s.pk]),
        }
        for s in qs[:limit]
    ]


def attention(user):
    """Ce qui bloque ou attend une décision dans les modules de l'enseignant."""
    items = []
    mine = Course.objects.filter(instructor=user)
    for c in mine.filter(status=Course.Status.DRAFT).order_by("code")[:4]:
        items.append({
            "kind": "draft", "title": f"{c.code} · {c.title} est en brouillon",
            "detail": f"{c.level} · invisible pour la classe tant qu’il n’est pas publié",
            "url": reverse("courses:back_course_detail", args=[c.pk]), "cta": "Ouvrir",
        })
    for q in (
        Quiz.objects.filter(course__instructor=user, is_practice=False)
        .annotate(n=Count("questions")).filter(n=0).select_related("course")[:4]
    ):
        items.append({
            "kind": "quiz", "title": f"Le quiz « {q.title} » n’a aucune question",
            "detail": f"{q.course.code} · {q.course.level}",
            "url": reverse("courses:back_quiz_detail", args=[q.pk]), "cta": "Ajouter",
        })
    for c in (
        mine.filter(status=Course.Status.PUBLISHED, is_visible=True)
        .annotate(r=Count("resources"), q=Count("quizzes"))
        .filter(r=0, q=0).order_by("code")[:4]
    ):
        items.append({
            "kind": "empty", "title": f"{c.code} · {c.title} est publié mais vide",
            "detail": f"Les étudiants de {c.level} voient un livre sans contenu",
            "url": reverse("courses:back_course_builder", args=[c.pk]), "cta": "Construire",
        })
    hidden = Resource.objects.filter(course__instructor=user, is_visible=False).count()
    if hidden:
        items.append({
            "kind": "hidden", "title": f"{hidden} ressource{'s' if hidden > 1 else ''} masquée{'s' if hidden > 1 else ''}",
            "detail": "Préparées mais non visibles par les étudiants",
            "url": reverse("courses:back_resource_library") + "?visibility=hidden", "cta": "Voir",
        })
    return items


def upcoming_deadlines(user, days=30):
    """Échéances des quiz et séries de l'enseignant, avec la participation réelle."""
    now = timezone.now()
    limit = now + timedelta(days=days)
    out = []
    for q in (
        Quiz.objects.filter(course__instructor=user, is_published=True, is_practice=False,
                            due_date__gte=now, due_date__lte=limit).select_related("course")
    ):
        enrolled = q.course.enrollments.count()
        done = QuizAttempt.objects.filter(quiz=q).values("student").distinct().count()
        out.append({"kind": "quiz", "kind_label": "Quiz", "title": q.title, "course": q.course,
                    "due": q.due_date, "done": done, "enrolled": enrolled, "done_label": "l’ont passé",
                    "url": reverse("courses:back_quiz_detail", args=[q.pk])})
    for s in (
        ExerciseSeries.objects.filter(course__instructor=user, is_published=True,
                                      due_date__gte=now, due_date__lte=limit).select_related("course")
    ):
        enrolled = s.course.enrollments.count()
        done = s.submissions.filter(
            status__in=[ExerciseSubmission.Status.SUBMITTED, ExerciseSubmission.Status.GRADED]
        ).count()
        out.append({"kind": "series", "kind_label": "Série", "title": s.title, "course": s.course,
                    "due": s.due_date, "done": done, "enrolled": enrolled, "done_label": "l’ont rendue",
                    "url": reverse("courses:back_series_detail", args=[s.pk])})
    out.sort(key=lambda d: d["due"])
    for d in out:
        local = timezone.localtime(d["due"])
        d["when"] = _day_label(d["due"], now)
        d["day"], d["month"] = local.day, local.strftime("%b")
        d["soon"] = (d["due"] - now) <= timedelta(hours=48)
        d["ratio"] = round(d["done"] * 100 / d["enrolled"]) if d["enrolled"] else 0
    return out


def recent_activity(user, limit=8):
    """Dernières actions des étudiants dans les modules de l'enseignant."""
    events = []
    for a in (
        QuizAttempt.objects.filter(quiz__course__instructor=user, quiz__is_practice=False)
        .select_related("student", "quiz", "quiz__course").order_by("-completed_at")[:limit]
    ):
        events.append({"when": a.completed_at, "who": a.student.get_full_name() or a.student.username,
                       "what": f"a passé « {a.quiz.title} »", "meta": f"{a.quiz.course.code} · {a.score:.0f} %",
                       "ok": a.passed, "kind": "quiz"})
    for s in (
        ExerciseSubmission.objects.filter(series__course__instructor=user, submitted_at__isnull=False)
        .select_related("student", "series", "series__course").order_by("-submitted_at")[:limit]
    ):
        events.append({"when": s.submitted_at, "who": s.student.get_full_name() or s.student.username,
                       "what": f"a rendu « {s.series.title} »", "meta": s.series.course.code,
                       "ok": True, "kind": "series"})
    events.sort(key=lambda e: e["when"], reverse=True)
    return events[:limit]


def day_subtitle(to_grade, deadlines, attention_items):
    if to_grade:
        return {"lead": f"{to_grade} rendu{'s' if to_grade > 1 else ''}",
                "rest": f" attend{'ent' if to_grade > 1 else ''} votre correction."}
    soon = next((d for d in deadlines if d["soon"]), None)
    if soon:
        return {"lead": f"{soon['kind_label']} « {soon['title']} »",
                "rest": f" ({soon['course'].level}) se termine {soon['when']} : "
                        f"{soon['done']} étudiant{'s' if soon['done'] > 1 else ''} sur {soon['enrolled']} {soon['done_label']}."}
    if attention_items:
        n = len(attention_items)
        return {"lead": f"{n} point{'s' if n > 1 else ''}", "rest": " de vos modules demande" + ("nt" if n > 1 else "") + " une décision."}
    if deadlines:
        d = deadlines[0]
        return {"lead": f"Prochaine échéance : « {d['title']} »", "rest": f" ({d['course'].level}), {d['when']}."}
    return {"lead": "", "rest": "Votre atelier est à jour. Ouvrez une classe pour continuer vos modules."}


def course_follow(course):
    """
    Suivi de la classe pour un module, chapitre par chapitre : pour chaque
    document, quiz et série, combien d'étudiants inscrits l'ont ouvert,
    réussi ou rendu. Tous les éléments sont listés (y compris masqués ou en
    brouillon), avec leur état côté Studio.
    """
    from .models import ResourceView
    from .module_book import build_module_book

    enrolled = course.enrollments.count()
    resources = list(course.resources.select_related("chapter").order_by("chapter__order", "order", "created_at"))
    quizzes = list(course.quizzes.filter(is_practice=False).order_by("order", "id"))
    series = list(ExerciseSeries.objects.filter(course=course).select_related("chapter").order_by("chapter__order", "order"))
    book = build_module_book(
        course, None, resources=resources, quizzes=quizzes, series=series,
        latest_attempts={}, submissions={}, opened_ids=set(), track=False,
    )
    opened = dict(
        ResourceView.objects.filter(resource__course=course)
        .values("resource").annotate(n=Count("student", distinct=True)).values_list("resource", "n")
    )
    attempted = dict(
        QuizAttempt.objects.filter(quiz__course=course)
        .values("quiz").annotate(n=Count("student", distinct=True)).values_list("quiz", "n")
    )
    passed = dict(
        QuizAttempt.objects.filter(quiz__course=course, passed=True)
        .values("quiz").annotate(n=Count("student", distinct=True)).values_list("quiz", "n")
    )
    subs = {}
    for s in ExerciseSubmission.objects.filter(series__course=course).values("series", "status"):
        d = subs.setdefault(s["series"], {"submitted": 0, "graded": 0})
        if s["status"] == ExerciseSubmission.Status.SUBMITTED:
            d["submitted"] += 1
        elif s["status"] == ExerciseSubmission.Status.GRADED:
            d["graded"] += 1

    for b in book["chapters"]:
        for it in b["items"]:
            obj = it["obj"]
            if it["kind"] == "resource":
                n = opened.get(obj.pk, 0)
                it["stat"] = {"n": n, "label": f"{n}/{enrolled} l’ont ouvert"}
                it["visible"] = obj.is_available_to_students
                it["edit_url"] = reverse("courses:back_resource_edit", args=[obj.pk])
            elif it["kind"] == "quiz":
                n = passed.get(obj.pk, 0)
                tried = attempted.get(obj.pk, 0)
                it["stat"] = {"n": n, "label": f"{n}/{enrolled} réussi · {tried} tentative{'s' if tried > 1 else ''}"}
                it["visible"] = obj.is_published
                it["edit_url"] = reverse("courses:back_quiz_detail", args=[obj.pk])
            else:
                d = subs.get(obj.pk, {"submitted": 0, "graded": 0})
                n = d["submitted"] + d["graded"]
                it["stat"] = {"n": n, "label": f"{n}/{enrolled} rendu{'s' if n > 1 else ''}", "to_grade": d["submitted"]}
                it["visible"] = obj.is_published
                it["edit_url"] = reverse("courses:back_series_detail", args=[obj.pk])
            it["ratio"] = round(it["stat"]["n"] * 100 / enrolled) if enrolled else 0
    book["enrolled"] = enrolled
    return book


def quiz_insights(quiz):
    """
    Lecture réelle d'un quiz : pour chaque question, part de bonnes réponses
    et répartition des choix (d'après les réponses enregistrées dans chaque
    tentative) ; pour chaque inscrit, meilleure et dernière tentative.
    """
    questions = list(quiz.questions.prefetch_related("choices").order_by("order", "id"))
    attempts = list(quiz.attempts.select_related("student").order_by("completed_at"))
    out_q = []
    for index, q in enumerate(questions, start=1):
        choices = list(q.choices.all())
        picks = {str(c.pk): 0 for c in choices}
        answered = 0
        for a in attempts:
            sel = (a.answers or {}).get(str(q.pk))
            if sel:
                answered += 1
                if sel in picks:
                    picks[sel] += 1
        correct_ids = {str(c.pk) for c in choices if c.is_correct}
        right = sum(n for k, n in picks.items() if k in correct_ids)
        out_q.append({
            "obj": q,
            "index": index,
            "answered": answered,
            "skipped": len(attempts) - answered,
            "rate": round(right * 100 / len(attempts)) if attempts else None,
            "choices": [
                {"obj": c, "n": picks[str(c.pk)],
                 "pct": round(picks[str(c.pk)] * 100 / len(attempts)) if attempts else 0}
                for c in choices
            ],
            "no_correct": not correct_ids,
        })
    rated = [x for x in out_q if x["rate"] is not None]
    hardest = min(rated, key=lambda x: x["rate"]) if rated else None

    per_student = {}
    for a in attempts:
        d = per_student.setdefault(a.student_id, {"student": a.student, "attempts": []})
        d["attempts"].append(a)
    rows = []
    for d in per_student.values():
        best = max(d["attempts"], key=lambda a: a.score)
        last = d["attempts"][-1]
        rows.append({
            "student": d["student"], "count": len(d["attempts"]), "best": round(best.score),
            "last": round(last.score), "last_at": last.completed_at,
            "passed": any(a.passed for a in d["attempts"]),
            "scores": [round(a.score) for a in d["attempts"][-8:]],
        })
    rows.sort(key=lambda r: (not r["passed"], -r["best"]))
    enrolled = list(
        Enrollment.objects.filter(course=quiz.course).select_related("student")
        .order_by("student__last_name", "student__first_name")
    )
    missing = [e.student for e in enrolled if e.student_id not in per_student]
    return {
        "questions": out_q,
        "hardest": hardest if hardest and hardest["rate"] is not None and len(rated) > 1 else None,
        "students": rows,
        "missing": missing,
        "enrolled": len(enrolled),
        "passed_students": sum(1 for r in rows if r["passed"]),
        "attempt_count": len(attempts),
    }
