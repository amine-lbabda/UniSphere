"""Advanced Academic Studio features (LLM when configured, heuristic fallback)."""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import timedelta

from django.db.models import Avg, Q
from django.urls import reverse
from django.utils import timezone

from .models import (
    Certificate,
    Choice,
    Course,
    CourseChapter,
    Enrollment,
    ExerciseItem,
    ExerciseSeries,
    Notification,
    Question,
    Quiz,
    QuizAttempt,
    Resource,
)
from .programs import PROGRAM_LABELS


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-zA-Zàâäéèêëïîôùûüç0-9]{3,}", (text or "").lower())]


def student_program(user) -> str:
    profile = getattr(user, "profile", None)
    return (profile.academic_level if profile else "") or ""


def prerequisites_status(user, course: Course) -> dict:
    """Check structured required_courses against student enrollments / progress."""
    required = list(course.required_courses.filter(status=Course.Status.PUBLISHED))
    if not required:
        return {"ok": True, "missing": [], "required": []}

    enrolled_ids = set(
        Enrollment.objects.filter(student=user, course__in=required).values_list(
            "course_id", flat=True
        )
    )
    missing = []
    for req in required:
        if req.pk not in enrolled_ids:
            missing.append(req)
            continue
        # Seuil de 60 % seulement si le prérequis est mesurable (évaluations
        # publiées) ; sinon l'inscription est le seul signal disponible.
        from .views import _module_progress

        prog = _module_progress(user, req)
        if prog["assessed"] and prog["assessment_percent"] < 60:
            missing.append(req)
    return {"ok": not missing, "missing": missing, "required": required}


def recommend_courses(user, limit: int = 5) -> list[Course]:
    """Personalized suggestions: same programme, not enrolled, boosted by category affinity."""
    program = student_program(user)
    enrolled_ids = set(
        Enrollment.objects.filter(student=user).values_list("course_id", flat=True)
    )
    qs = Course.objects.filter(
        status=Course.Status.PUBLISHED,
        is_visible=True,
    ).select_related("category", "instructor")
    if program:
        qs = qs.filter(level=program)
    qs = qs.exclude(pk__in=enrolled_ids)

    # Affinity: categories of enrolled courses
    cat_ids = set(
        Course.objects.filter(pk__in=enrolled_ids)
        .exclude(category_id=None)
        .values_list("category_id", flat=True)
    )
    preferred = list(qs.filter(category_id__in=cat_ids).order_by("-updated_at")[:limit])
    if len(preferred) >= limit:
        return preferred
    extra = list(
        qs.exclude(pk__in=[c.pk for c in preferred]).order_by("-published_at", "-updated_at")[
            : limit - len(preferred)
        ]
    )
    return preferred + extra


def generate_chapter_summary(chapter: CourseChapter, level_code: str = "") -> str:
    """Build a chapter summary from linked resource titles/descriptions."""
    resources = list(chapter.resources.filter(is_visible=True).order_by("order", "id"))
    level_label = PROGRAM_LABELS.get(level_code, level_code or "général")
    lines = [
        f"Résumé du chapitre « {chapter.title} » "
        f"(niveau {level_label}).",
        "",
    ]
    if not resources:
        lines.append(
            "Aucune ressource liée pour le moment. Ajoutez des documents ou vidéos "
            "pour enrichir ce résumé."
        )
    else:
        lines.append("Points clés à retenir :")
        for i, r in enumerate(resources, start=1):
            blurb = (r.description or "").strip()
            if blurb:
                blurb = blurb.split("\n")[0][:180]
            else:
                blurb = f"Consulter la ressource « {r.title} » ({r.get_resource_type_display()})."
            # Slight adaptation by level year heuristic
            if level_code and level_code.startswith(("1", "L1")):
                tone = "Introduction :"
            elif level_code and level_code[0] in "34":
                tone = "Approfondissement :"
            else:
                tone = "À retenir :"
            lines.append(f"{i}. {tone} {r.title} — {blurb}")
        lines.append("")
        lines.append(
            "Conseil d’étude : parcourez les ressources dans l’ordre du chapitre, "
            "puis vérifiez vos acquis avec un quiz du module."
        )
    return "\n".join(lines).strip()


def save_chapter_summaries(chapter: CourseChapter, levels: list[str] | None = None) -> CourseChapter:
    levels = levels or [chapter.course.level]
    base = generate_chapter_summary(chapter, chapter.course.level)
    chapter.summary = base
    by_level = dict(chapter.summary_by_level or {})
    for code in levels:
        by_level[code] = generate_chapter_summary(chapter, code)
    chapter.summary_by_level = by_level
    chapter.save(update_fields=["summary", "summary_by_level"])
    return chapter


def _apply_quiz_payload(quiz: Quiz, payload: dict, *, max_questions: int = 5) -> int:
    """Populate quiz questions from LLM/heuristic payload. Returns question count."""
    questions = payload.get("questions") or []
    count = 0
    for idx, raw in enumerate(questions[:max_questions], start=1):
        text = (raw.get("text") or "").strip()
        choices = raw.get("choices") or []
        if not text or len(choices) < 2:
            continue
        q = Question.objects.create(quiz=quiz, text=text[:2000], points=1, order=idx)
        seen_correct = False
        for c in choices[:6]:
            ctext = (c.get("text") or "").strip()
            if not ctext:
                continue
            is_correct = bool(c.get("is_correct")) and not seen_correct
            if is_correct:
                seen_correct = True
            Choice.objects.create(question=q, text=ctext[:400], is_correct=is_correct)
        if not seen_correct and q.choices.exists():
            first = q.choices.first()
            first.is_correct = True
            first.save(update_fields=["is_correct"])
        count += 1
    return count


def generate_quiz_from_content(
    course: Course,
    *,
    chapter: CourseChapter | None = None,
    max_questions: int = 5,
    created_by=None,
    practice: bool = False,
) -> Quiz:
    """
    Create a quiz from course/chapter content.
    Uses OpenAI-compatible LLM when OPENAI_API_KEY is set; else local heuristics.
    Official quizzes are draft (unpublished). Practice quizzes are published for the student.
    """
    from .llm import generate_quiz_payload, llm_configured

    title_suffix = f" — {chapter.title}" if chapter else ""
    if practice:
        title = f"Entraînement{title_suffix}"[:200]
        description = (
            "Quiz d’entraînement généré à partir du contenu du cours. "
            "Il ne compte pas dans la progression officielle."
        )
        is_published = True
        is_practice = True
    else:
        title = f"Quiz généré{title_suffix}"[:200]
        description = (
            "Quiz généré automatiquement à partir du contenu pédagogique. "
            "Relisez et publiez après vérification."
        )
        is_published = False
        is_practice = False

    source = "heuristic"
    payload = None
    if llm_configured():
        payload = generate_quiz_payload(
            course, chapter, n_questions=max_questions, practice=practice
        )
        if payload:
            source = "llm"
            if payload.get("title"):
                title = str(payload["title"])[:200]
            if payload.get("description"):
                description = str(payload["description"])[:2000]

    quiz = Quiz.objects.create(
        course=course,
        chapter=chapter,
        title=title,
        description=description,
        is_published=is_published,
        is_practice=is_practice,
        created_by=created_by,
        generation_source=source,
        passing_score=50 if practice else 60,
        order=(course.quizzes.order_by("-order").values_list("order", flat=True).first() or 0)
        + 1,
    )

    created = 0
    if payload:
        created = _apply_quiz_payload(quiz, payload, max_questions=max_questions)

    if created == 0:
        quiz.generation_source = "heuristic"
        quiz.save(update_fields=["generation_source"])
        resources = course.resources.all().order_by("order", "id")
        if chapter:
            resources = resources.filter(chapter=chapter)
        resources = list(resources[:max_questions]) or list(
            course.resources.all().order_by("order", "id")[:max_questions]
        )
        if not resources:
            q = Question.objects.create(
                quiz=quiz,
                text=f"Quel est le code du module « {course.title} » ?",
                points=1,
                order=1,
            )
            Choice.objects.create(question=q, text=course.code, is_correct=True)
            Choice.objects.create(question=q, text="AUTO-000", is_correct=False)
            Choice.objects.create(question=q, text="GEN-999", is_correct=False)
            Choice.objects.create(question=q, text="N/A", is_correct=False)
        else:
            for idx, resource in enumerate(resources, start=1):
                q = Question.objects.create(
                    quiz=quiz,
                    text=(
                        f"D’après le contenu du cours, quelle affirmation "
                        f"correspond le mieux à « {resource.title} » ?"
                    ),
                    points=1,
                    order=idx,
                )
                correct = (
                    (resource.description or "").strip().split("\n")[0][:120]
                    or f"Ressource {resource.get_resource_type_display()} du module {course.code}"
                )
                distractors = [
                    f"Une ressource hors sujet pour {course.code}",
                    f"Un contenu réservé à un autre parcours que {course.level}",
                    f"Un exercice sans lien avec « {resource.title} »",
                ]
                Choice.objects.create(question=q, text=correct[:400], is_correct=True)
                for d in distractors:
                    Choice.objects.create(question=q, text=d[:400], is_correct=False)
    return quiz


def generate_exercise_series_from_content(
    course: Course,
    chapter: CourseChapter,
    *,
    created_by=None,
    n_items: int = 4,
    publish: bool = False,
) -> ExerciseSeries:
    """Generate a chapter exercise series (LLM or heuristic). Draft by default."""
    from .llm import generate_series_payload, llm_configured

    title = f"Série — {chapter.title}"[:200]
    instructions = (
        f"Travaillez les exercices du chapitre « {chapter.title} ». "
        "Rendez une réponse écrite et/ou des fichiers (PDF, image, document). "
        "Soyez précis et justifiez vos démarches."
    )
    max_score = 20
    source = "heuristic"
    payload = None
    if llm_configured():
        payload = generate_series_payload(course, chapter, n_items=n_items)
        if payload:
            source = "llm"
            if payload.get("title"):
                title = str(payload["title"])[:200]
            if payload.get("instructions"):
                instructions = str(payload["instructions"])[:4000]
            if payload.get("max_score"):
                try:
                    max_score = max(1, int(payload["max_score"]))
                except (TypeError, ValueError):
                    pass

    series = ExerciseSeries.objects.create(
        course=course,
        chapter=chapter,
        title=title,
        instructions=instructions,
        max_score=max_score,
        is_published=publish,
        generated_by_ai=(source == "llm"),
        generation_source=source,
        created_by=created_by,
        order=(
            course.exercise_series.order_by("-order").values_list("order", flat=True).first()
            or 0
        )
        + 1,
    )

    items = (payload or {}).get("items") or []
    created = 0
    for idx, raw in enumerate(items[:n_items], start=1):
        prompt = (raw.get("prompt") or "").strip()
        if not prompt:
            continue
        try:
            pts = int(raw.get("max_points") or 5)
        except (TypeError, ValueError):
            pts = 5
        ExerciseItem.objects.create(
            series=series,
            title=(raw.get("title") or f"Exercice {idx}")[:200],
            prompt=prompt[:5000],
            hints=(raw.get("hints") or "")[:2000],
            max_points=max(1, pts),
            order=idx,
        )
        created += 1

    if created == 0:
        series.generation_source = "heuristic"
        series.generated_by_ai = False
        series.save(update_fields=["generation_source", "generated_by_ai"])
        resources = list(
            course.resources.filter(chapter=chapter).order_by("order", "id")[:n_items]
        )
        if not resources:
            resources = list(course.resources.order_by("order", "id")[:n_items])
        if not resources:
            ExerciseItem.objects.create(
                series=series,
                title="Synthèse du chapitre",
                prompt=(
                    f"Rédigez une synthèse structurée du chapitre « {chapter.title} » "
                    f"du module {course.code}. Illustrez avec un exemple concret et "
                    "listez 3 points à retravailler."
                ),
                hints="Utilisez les ressources du chapitre. Format: texte ou PDF.",
                max_points=10,
                order=1,
            )
            ExerciseItem.objects.create(
                series=series,
                title="Application",
                prompt=(
                    "Proposez un exercice d’application personnel basé sur "
                    f"« {chapter.title} » et résolvez-le étape par étape."
                ),
                hints="Joignez une image/schéma si utile.",
                max_points=10,
                order=2,
            )
        else:
            for idx, r in enumerate(resources, start=1):
                ExerciseItem.objects.create(
                    series=series,
                    title=f"Travail sur « {r.title} »"[:200],
                    prompt=(
                        f"À partir de la ressource « {r.title} » "
                        f"({r.get_resource_type_display()}), "
                        "répondez aux questions suivantes :\n"
                        "1) Quelle notion clé devez-vous maîtriser ?\n"
                        "2) Donnez un exemple concret / mini-exercice résolu.\n"
                        "3) Indiquez une erreur fréquente et comment l’éviter."
                    ),
                    hints="Vous pouvez joindre PDF, image ou notes manuscrites scannées.",
                    max_points=max(1, max_score // max(1, len(resources))),
                    order=idx,
                )
    return series


def assistant_answer(course: Course, question: str, level_code: str = "") -> dict:
    """
    Teaching assistant grounded in course content.
    Uses the real LLM (Groq/OpenAI-compatible) when configured; heuristic fallback otherwise.
    """
    from .llm import assistant_reply, llm_configured

    level_label = PROGRAM_LABELS.get(level_code, level_code or course.level)
    sources = []
    for r in course.resources.select_related("chapter").order_by("order", "id")[:8]:
        sources.append(
            {
                "title": r.title,
                "type": r.get_resource_type_display(),
                "chapter": r.chapter.title if r.chapter_id else "",
            }
        )

    if llm_configured():
        llm_text = assistant_reply(course, question, level_code=level_code)
        if llm_text:
            return {
                "answer": llm_text,
                "sources": sources,
                "engine": "llm",
            }

    # Fallback local (uniquement si LLM indisponible / erreur API)
    q_tokens = set(_tokenize(question))
    hits = []
    for r in course.resources.select_related("chapter").all():
        blob = " ".join(
            [
                r.title,
                r.description or "",
                r.get_resource_type_display(),
                r.chapter.title if r.chapter_id else "",
                (r.chapter.summary if r.chapter_id else "") or "",
            ]
        )
        tokens = set(_tokenize(blob))
        score = len(q_tokens & tokens)
        if score:
            hits.append((score, r))
    hits.sort(key=lambda x: (-x[0], x[1].order, x[1].pk))

    if not hits:
        # Still try chapter summaries for "résumé" style questions
        chapter_bits = []
        for ch in course.chapters.order_by("order", "id"):
            summary = ch.summary_for_level(level_code or course.level) or ch.summary
            if summary:
                chapter_bits.append(f"### {ch.title}\n{summary}")
        if chapter_bits:
            answer = (
                f"Résumé disponible pour « {course.title} » ({level_label}) :\n\n"
                + "\n\n".join(chapter_bits)
            )
            return {"answer": answer, "sources": sources, "engine": "heuristic"}
        answer = (
            f"L’assistant IA n’a pas pu répondre pour le moment "
            f"(configurez OPENAI_API_KEY / vérifiez Groq). "
            f"Question : « {question} ». "
            f"Ouvrez les ressources du module « {course.title} » puis réessayez."
        )
        return {"answer": answer, "sources": sources, "engine": "heuristic"}

    top = hits[:3]
    lines = [
        f"Assistant (mode secours local) — {course.code} ({level_label})",
        "",
        f"Question : {question}",
        "",
        "Éléments trouvés dans le module :",
    ]
    local_sources = []
    for score, r in top:
        excerpt = (r.description or "").strip() or (
            f"Ressource « {r.title} » ({r.get_resource_type_display()})."
        )
        chapter_bit = f" · {r.chapter.title}" if r.chapter_id else ""
        lines.append(f"• {r.title}{chapter_bit} — {excerpt[:280]}")
        local_sources.append(
            {
                "title": r.title,
                "type": r.get_resource_type_display(),
                "chapter": r.chapter.title if r.chapter_id else "",
                "score": score,
            }
        )
        if r.chapter_id:
            summary = r.chapter.summary_for_level(level_code or course.level)
            if summary:
                lines.append("")
                lines.append(f"Résumé du chapitre « {r.chapter.title} » :")
                lines.append(summary[:800])
                break
    lines.append("")
    lines.append(
        "Note : activez le LLM (OPENAI_API_KEY) pour des réponses rédigées complètes."
    )
    return {"answer": "\n".join(lines), "sources": local_sources, "engine": "heuristic"}


def _certificate_code(student_id: int, course_id: int) -> str:
    raw = f"{student_id}-{course_id}-{secrets.token_hex(4)}-{timezone.now().timestamp()}"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12].upper()
    return f"UNI-{digest}"


def maybe_issue_certificate(user, course: Course, progress: dict | None = None) -> Certificate | None:
    """Issue a certificate when module progress reaches completion."""
    from .views import _module_progress

    prog = progress or _module_progress(user, course)
    # Un certificat de réussite exige des évaluations publiées et tout le module
    # accompli (documents ouverts + évaluations) : ouvrir ne suffit pas.
    if not prog.get("assessed") or prog.get("percent", 0) < 100:
        return None
    existing = Certificate.objects.filter(student=user, course=course).first()
    if existing:
        return existing

    attempts = QuizAttempt.objects.filter(student=user, quiz__course=course)
    avg = attempts.aggregate(a=Avg("score"))["a"] or 0
    cert = Certificate.objects.create(
        student=user,
        course=course,
        code=_certificate_code(user.pk, course.pk),
        score_average=round(float(avg), 1),
        progress_percent=int(prog["percent"]),
    )
    Notification.objects.create(
        recipient=user,
        kind=Notification.Kind.MILESTONE,
        title=f"Certificat — {course.code}",
        message=(
            f"Félicitations ! Vous avez obtenu le certificat de réussite pour "
            f"« {course.title} »."
        ),
        level=Notification.Level.SUCCESS,
        link=reverse("courses:student_certificate_detail", args=[cert.pk]),
        course=course,
    )
    return cert


def send_deadline_reminders(within_hours: int = 72) -> int:
    """Notify enrolled students about quizzes due soon. Idempotent per quiz/day."""
    now = timezone.now()
    horizon = now + timedelta(hours=within_hours)
    quizzes = (
        Quiz.objects.filter(
            is_published=True,
            due_date__isnull=False,
            due_date__gte=now,
            due_date__lte=horizon,
            course__status=Course.Status.PUBLISHED,
            course__is_visible=True,
        )
        .select_related("course")
    )
    created = 0
    day_key = now.strftime("%Y-%m-%d")
    for quiz in quizzes:
        enrollments = Enrollment.objects.filter(course=quiz.course).select_related(
            "student"
        )
        due_label = timezone.localtime(quiz.due_date).strftime("%d/%m/%Y %H:%M")
        title = f"Échéance quiz — {quiz.course.code}"
        marker = f"[deadline:{quiz.pk}:{day_key}]"
        for enr in enrollments:
            if Notification.objects.filter(
                recipient=enr.student,
                course=quiz.course,
                title=title,
                message__contains=marker,
            ).exists():
                continue
            Notification.objects.create(
                recipient=enr.student,
                kind=Notification.Kind.DEADLINE,
                title=title,
                message=(
                    f"{marker} Le quiz « {quiz.title} » est à rendre avant le {due_label}."
                ),
                level=Notification.Level.DEADLINE,
                link=reverse("courses:front_quiz_take", args=[quiz.pk]),
                course=quiz.course,
            )
            created += 1
    return created


def apply_advanced_course_filters(qs, cleaned: dict):
    """Shared advanced filtering for catalog / teacher / admin lists."""
    q = (cleaned.get("q") or "").strip()
    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(code__icontains=q)
            | Q(description__icontains=q)
            | Q(short_description__icontains=q)
            | Q(instructor__first_name__icontains=q)
            | Q(instructor__last_name__icontains=q)
            | Q(instructor__username__icontains=q)
        )
    category = cleaned.get("category")
    if category:
        qs = qs.filter(category=category)
    level = cleaned.get("level")
    if level:
        qs = qs.filter(level=level)
    status = cleaned.get("status")
    if status:
        qs = qs.filter(status=status)
    sort = cleaned.get("sort") or "recent"
    if sort == "title":
        qs = qs.order_by("title")
    elif sort == "code":
        qs = qs.order_by("code")
    elif sort == "hours":
        qs = qs.order_by("-duration_hours", "title")
    else:
        qs = qs.order_by("-updated_at")
    return qs
