"""Exercise series: AI generation, student submissions, teacher grading."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    Course,
    CourseChapter,
    Enrollment,
    ExerciseSeries,
    ExerciseSubmission,
    ExerciseSubmissionFile,
    Notification,
)
from .roles import student_required, teacher_required
from .smart_features import generate_exercise_series_from_content, student_program
from .views import _notify, _unread_count


def _owned_series(request, pk):
    return get_object_or_404(
        ExerciseSeries.objects.select_related("course", "chapter"),
        pk=pk,
        course__instructor=request.user,
    )


@login_required
@teacher_required
@require_POST
def back_generate_exercise_series(request, pk):
    chapter = get_object_or_404(
        CourseChapter.objects.select_related("course"),
        pk=pk,
        course__instructor=request.user,
    )
    publish = request.POST.get("publish") == "1"
    series = generate_exercise_series_from_content(
        chapter.course,
        chapter,
        created_by=request.user,
        publish=publish,
    )
    src = "IA" if series.generation_source == "llm" else "heuristique"
    messages.success(
        request,
        f"Série « {series.title} » générée ({src})"
        + (" et publiée." if publish else " en brouillon — publiez après relecture."),
    )
    return redirect("courses:back_series_detail", pk=series.pk)


def _late_label(submitted_at, due):
    """Retard réel d'un rendu par rapport à l'échéance (texte court), ou ''."""
    if not (submitted_at and due) or submitted_at <= due:
        return ""
    delta = submitted_at - due
    hours = int(delta.total_seconds() // 3600)
    if hours < 1:
        return "en retard de moins d’une heure"
    if hours < 48:
        return f"en retard de {hours} h"
    return f"en retard de {delta.days} jours"


@login_required
@teacher_required
def back_series_detail(request, pk):
    """Série : énoncés, pile de copies (à corriger d'abord) et élèves sans rendu."""
    series = _owned_series(request, pk)
    items = list(series.items.all())
    S = ExerciseSubmission.Status
    submissions = list(
        series.submissions.select_related("student", "student__profile")
        .prefetch_related("files")
    )
    order = {S.SUBMITTED: 0, S.RETURNED: 1, S.GRADED: 2, S.DRAFT: 3}
    submissions.sort(key=lambda x: (order.get(x.status, 9), x.submitted_at or x.updated_at))
    for sub in submissions:
        sub.late_label = _late_label(sub.submitted_at, series.due_date)
    handed = {sub.student_id for sub in submissions if sub.status != S.DRAFT}
    enrolled = list(
        Enrollment.objects.filter(course=series.course)
        .select_related("student").order_by("student__last_name", "student__first_name")
    )
    graded = [x for x in submissions if x.status == S.GRADED and x.score is not None]
    stats = {
        "enrolled": len(enrolled),
        "handed": len(handed),
        "to_grade": sum(1 for x in submissions if x.status == S.SUBMITTED),
        "graded": len(graded),
        "returned": sum(1 for x in submissions if x.status == S.RETURNED),
        "average": round(sum(x.score for x in graded) / len(graded), 1) if graded else None,
        "ratio": round(len(handed) * 100 / len(enrolled)) if enrolled else 0,
    }
    return render(
        request,
        "courses/back/series_detail.html",
        {
            "series": series,
            "course": series.course,
            "chapter": series.chapter,
            "items": items,
            "total_points": sum(i.max_points for i in items),
            "submissions": [x for x in submissions if x.status != S.DRAFT],
            "drafts": sum(1 for x in submissions if x.status == S.DRAFT),
            "missing": [e.student for e in enrolled if e.student_id not in handed],
            "stats": stats,
            "first_to_grade": next((x for x in submissions if x.status == S.SUBMITTED), None),
        },
    )


@login_required
@teacher_required
@require_POST
def back_series_toggle_publish(request, pk):
    series = _owned_series(request, pk)
    series.is_published = not series.is_published
    series.save(update_fields=["is_published", "updated_at"])
    messages.success(
        request,
        "Série publiée aux étudiants."
        if series.is_published
        else "Série repassée en brouillon.",
    )
    return redirect("courses:back_series_detail", pk=series.pk)


@login_required
@teacher_required
def back_submission_grade(request, pk):
    submission = get_object_or_404(
        ExerciseSubmission.objects.select_related(
            "series",
            "series__course",
            "series__chapter",
            "student",
        ).prefetch_related("files", "series__items"),
        pk=pk,
        series__course__instructor=request.user,
    )
    series = submission.series
    if request.method == "POST":
        feedback = (request.POST.get("teacher_feedback") or "").strip()
        score_raw = (request.POST.get("score") or "").strip()
        action = request.POST.get("action") or "grade"
        score = None
        if score_raw:
            try:
                score = float(score_raw.replace(",", "."))
            except ValueError:
                messages.error(request, "Note invalide.")
                return redirect("courses:back_submission_grade", pk=pk)
            if score < 0 or score > series.max_score:
                messages.error(
                    request,
                    f"La note doit être entre 0 et {series.max_score}.",
                )
                return redirect("courses:back_submission_grade", pk=pk)

        submission.teacher_feedback = feedback
        submission.score = score
        submission.graded_by = request.user
        submission.graded_at = timezone.now()
        if action == "return":
            submission.status = ExerciseSubmission.Status.RETURNED
            msg = "Rendu renvoyé à l’étudiant pour retravail."
        else:
            submission.status = ExerciseSubmission.Status.GRADED
            msg = "Correction enregistrée."
        submission.save()
        _notify(
            submission.student,
            f"Correction — {series.title}",
            (
                f"Votre série « {series.title} » a été corrigée"
                + (f" (note {score}/{series.max_score})" if score is not None else "")
                + "."
            ),
            level=Notification.Level.SUCCESS
            if action != "return"
            else Notification.Level.WARNING,
            link=reverse("courses:student_series_detail", args=[series.pk]),
            course=series.course,
        )
        if request.POST.get("then") == "next":
            nxt = (
                ExerciseSubmission.objects.filter(
                    series=series, status=ExerciseSubmission.Status.SUBMITTED
                ).exclude(pk=submission.pk).order_by("submitted_at").first()
            )
            if nxt:
                messages.success(request, f"{msg} Copie suivante.")
                return redirect("courses:back_submission_grade", pk=nxt.pk)
        messages.success(request, msg)
        return redirect("courses:back_series_detail", pk=series.pk)

    queue = list(
        ExerciseSubmission.objects.filter(series=series, status=ExerciseSubmission.Status.SUBMITTED)
        .order_by("submitted_at").values_list("pk", flat=True)
    )
    return render(
        request,
        "courses/back/submission_grade.html",
        {
            "submission": submission,
            "series": series,
            "course": series.course,
            "items": series.items.all(),
            "late_label": _late_label(submission.submitted_at, series.due_date),
            "queue_count": len(queue),
            "has_next": any(pk_ != submission.pk for pk_ in queue),
            "profile": getattr(submission.student, "profile", None),
        },
    )


@login_required
@teacher_required
def back_course_submissions(request, pk):
    course = get_object_or_404(Course, pk=pk, instructor=request.user)
    submissions = (
        ExerciseSubmission.objects.filter(series__course=course)
        .exclude(status=ExerciseSubmission.Status.DRAFT)
        .select_related("student", "series", "series__chapter")
        .order_by("-submitted_at", "-updated_at")
    )
    series_list = course.exercise_series.select_related("chapter").order_by(
        "chapter__order", "order"
    )
    return render(
        request,
        "courses/back/course_submissions.html",
        {
            "course": course,
            "submissions": submissions,
            "series_list": series_list,
        },
    )


@login_required
@student_required
def student_series_detail(request, pk):
    series = get_object_or_404(
        ExerciseSeries.objects.select_related("course", "chapter").prefetch_related(
            "items"
        ),
        pk=pk,
        is_published=True,
        course__status=Course.Status.PUBLISHED,
        course__is_visible=True,
    )
    program = student_program(request.user)
    if series.course.level != program:
        messages.error(request, "Cette série n’est pas destinée à votre parcours.")
        return redirect("courses:student_dashboard")
    if not Enrollment.objects.filter(
        student=request.user, course=series.course
    ).exists():
        messages.error(request, "Inscrivez-vous au module pour rendre ce travail.")
        return redirect("courses:front_detail", slug=series.course.slug)

    submission, _ = ExerciseSubmission.objects.get_or_create(
        series=series, student=request.user
    )
    if request.method == "POST":
        action = request.POST.get("action") or "save"
        text = (request.POST.get("text_answer") or "").strip()
        submission.text_answer = text
        for f in request.FILES.getlist("files"):
            ExerciseSubmissionFile.objects.create(
                submission=submission,
                file=f,
                original_name=getattr(f, "name", "")[:255],
            )
        if action == "submit":
            if not submission.text_answer and not submission.files.exists():
                messages.error(
                    request,
                    "Ajoutez une réponse écrite ou au moins un fichier avant de soumettre.",
                )
            else:
                submission.status = ExerciseSubmission.Status.SUBMITTED
                submission.submitted_at = timezone.now()
                submission.save()
                _notify(
                    series.course.instructor,
                    f"Rendu reçu — {series.title}",
                    f"{request.user.get_full_name() or request.user.username} a soumis « {series.title} ».",
                    link=reverse("courses:back_submission_grade", args=[submission.pk]),
                    course=series.course,
                )
                messages.success(request, "Travail soumis. L’enseignant pourra le corriger.")
                return redirect("courses:student_series_detail", pk=series.pk)
        else:
            if submission.status == ExerciseSubmission.Status.RETURNED:
                pass
            elif submission.status != ExerciseSubmission.Status.GRADED:
                submission.status = ExerciseSubmission.Status.DRAFT
            submission.save()
            messages.success(request, "Brouillon enregistré.")
            return redirect("courses:student_series_detail", pk=series.pk)

    return render(
        request,
        "courses/student/series_detail.html",
        {
            "series": series,
            "course": series.course,
            "chapter": series.chapter,
            "items": series.items.all(),
            "submission": submission,
            "can_edit": submission.status
            in (
                ExerciseSubmission.Status.DRAFT,
                ExerciseSubmission.Status.RETURNED,
            ),
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@student_required
@require_POST
def student_generate_practice_quiz(request, slug):
    course = get_object_or_404(
        Course,
        slug=slug,
        status=Course.Status.PUBLISHED,
        is_visible=True,
    )
    program = student_program(request.user)
    if course.level != program:
        messages.error(request, "Ce module n’est pas destiné à votre parcours.")
        return redirect("courses:student_dashboard")
    if not Enrollment.objects.filter(student=request.user, course=course).exists():
        messages.error(request, "Inscrivez-vous au module pour générer un entraînement.")
        return redirect("courses:front_detail", slug=slug)

    chapter = None
    chapter_id = request.POST.get("chapter")
    if chapter_id:
        chapter = CourseChapter.objects.filter(pk=chapter_id, course=course).first()

    from .smart_features import generate_quiz_from_content
    from .llm import llm_configured

    quiz = generate_quiz_from_content(
        course,
        chapter=chapter,
        max_questions=5,
        created_by=request.user,
        practice=True,
    )
    src = "IA" if quiz.generation_source == "llm" else "contenu du cours"
    messages.success(
        request,
        f"Quiz d’entraînement généré à partir du {src}. Entraînez-vous sans impact sur la note.",
    )
    if not llm_configured():
        messages.info(
            request,
            "Astuce: configurez OPENAI_API_KEY pour des questions plus riches via LLM.",
        )
    return redirect("courses:front_quiz_take", pk=quiz.pk)
