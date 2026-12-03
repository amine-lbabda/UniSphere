"""Student learning-path helpers — coherent course continuation."""

from __future__ import annotations

from django.urls import reverse

from .models import Certificate, CourseChapter


def build_learning_path(course, user, visible_resources, published_quizzes, latest_attempts):
    """
    Build an ordered learning path:
    chapters (resources → quizzes + summary) → unassigned resources → course quizzes.
    Next step = first unfinished item in pedagogical order (study then validate).
    """
    chapters = list(course.chapters.order_by("order", "id"))
    resources_by_chapter = {}
    unassigned_resources = []
    for r in visible_resources:
        if r.chapter_id:
            resources_by_chapter.setdefault(r.chapter_id, []).append(r)
        else:
            unassigned_resources.append(r)

    quizzes_by_chapter = {}
    course_quizzes = []
    for q in published_quizzes:
        if q.chapter_id:
            quizzes_by_chapter.setdefault(q.chapter_id, []).append(q)
        else:
            course_quizzes.append(q)

    level = getattr(getattr(user, "profile", None), "academic_level", "") or course.level
    steps = []
    chapter_blocks = []

    for index, ch in enumerate(chapters, start=1):
        res_list = resources_by_chapter.get(ch.pk, [])
        quiz_list = quizzes_by_chapter.get(ch.pk, [])
        quiz_cards = []

        for r in res_list:
            open_url = r.url or (r.file.url if r.file else "")
            if open_url:
                steps.append(
                    {
                        "kind": "resource",
                        "label": f"Étudier « {r.title} »",
                        "url": open_url,
                        "external": True,
                        "chapter": ch.title,
                    }
                )

        for q in quiz_list:
            attempt = latest_attempts.get(q.pk)
            done = bool(attempt and attempt.passed)
            quiz_cards.append(
                {
                    "quiz": q,
                    "attempt": attempt,
                    "done": done,
                }
            )
            if not done:
                steps.append(
                    {
                        "kind": "quiz",
                        "label": f"Passer le quiz « {q.title} »",
                        "url": reverse("courses:front_quiz_take", args=[q.pk]),
                        "external": False,
                        "chapter": ch.title,
                    }
                )

        quizzes_done = all(qc["done"] for qc in quiz_cards) if quiz_cards else True
        has_material = bool(res_list or quiz_cards)
        chapter_blocks.append(
            {
                "index": index,
                "chapter": ch,
                "title": ch.title,
                "summary": ch.summary_for_level(level) or ch.summary,
                "resources": res_list,
                "quiz_cards": quiz_cards,
                "done": has_material and quizzes_done,
            }
        )

    for r in unassigned_resources:
        open_url = r.url or (r.file.url if r.file else "")
        if open_url:
            steps.append(
                {
                    "kind": "resource",
                    "label": f"Étudier « {r.title} »",
                    "url": open_url,
                    "external": True,
                    "chapter": "Contenu du module",
                }
            )

    unassigned_quiz_cards = []
    for q in course_quizzes:
        attempt = latest_attempts.get(q.pk)
        done = bool(attempt and attempt.passed)
        unassigned_quiz_cards.append(
            {
                "quiz": q,
                "attempt": attempt,
                "done": done,
            }
        )
        if not done:
            steps.append(
                {
                    "kind": "quiz",
                    "label": f"Passer le quiz « {q.title} »",
                    "url": reverse("courses:front_quiz_take", args=[q.pk]),
                    "external": False,
                    "chapter": "Évaluations",
                }
            )

    # Next step: study chapters first; once an attempt exists (or no resources), go to quiz
    has_content = bool(
        chapter_blocks or unassigned_resources or unassigned_quiz_cards
    )
    unfinished_quiz = next((s for s in steps if s["kind"] == "quiz"), None)
    has_study = bool(
        unassigned_resources or any(b["resources"] for b in chapter_blocks)
    )
    any_attempt = any(bool(a) for a in latest_attempts.values())
    if unfinished_quiz and (any_attempt or not has_study):
        next_step = unfinished_quiz
    elif has_content:
        next_step = {
            "kind": "path",
            "label": (
                "Ouvrir les ressources"
                if not any_attempt
                else "Revoir les ressources"
            ),
            "url": "#chapters",
            "external": False,
            "chapter": "Sur cette page",
        }
    else:
        next_step = None

    certificate = None
    if user and user.is_authenticated:
        certificate = Certificate.objects.filter(student=user, course=course).first()

    return {
        "chapter_blocks": chapter_blocks,
        "unassigned_resources": unassigned_resources,
        "unassigned_quiz_cards": unassigned_quiz_cards,
        "next_step": next_step,
        "steps_total": len(steps),
        "certificate": certificate,
        "has_content": has_content,
    }


def ensure_course_has_intro_chapter(course):
    """
    If a course has visible resources/quizzes but no chapters, create an Introduction
    chapter and attach unassigned items so the student path is coherent.
    Safe/idempotent.
    """
    if course.chapters.exists():
        return course.chapters.order_by("order", "id").first()
    if not course.resources.exists() and not course.quizzes.exists():
        return None
    chapter = CourseChapter.objects.create(
        course=course,
        title="Introduction",
        order=1,
        summary=(
            f"Parcours d’introduction au module « {course.title} ». "
            "Étudiez les ressources dans l’ordre, puis validez vos acquis avec le quiz."
        ),
    )
    course.resources.filter(chapter__isnull=True).update(chapter=chapter)
    course.quizzes.filter(chapter__isnull=True).update(chapter=chapter)
    return chapter
