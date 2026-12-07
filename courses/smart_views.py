"""Views for advanced UniSphere features (certificates, assistant, generation)."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import Certificate, Course, CourseChapter, Enrollment, Quiz
from .roles import student_required, teacher_required, user_is_student
from .smart_features import (
    assistant_answer,
    generate_quiz_from_content,
    maybe_issue_certificate,
    prerequisites_status,
    recommend_courses,
    save_chapter_summaries,
    send_deadline_reminders,
    student_program,
)
from .views import _module_progress, _unread_count


def _owned_course(request, pk):
    return get_object_or_404(Course, pk=pk, instructor=request.user)


@login_required
@student_required
def student_certificates(request):
    # Les rappels d’échéance ne sont plus envoyés pendant une simple consultation :
    # commande `manage.py send_deadline_reminders` ou bouton du Studio.
    # Opportunistic issue for completed enrolled courses
    for enr in Enrollment.objects.filter(student=request.user).select_related("course"):
        prog = _module_progress(request.user, enr.course)
        maybe_issue_certificate(request.user, enr.course, prog)

    from .student_record import certificate_paths

    certs, paths = certificate_paths(request.user)
    certs = sorted(certs, key=lambda c: c.issued_at, reverse=True)
    return render(
        request,
        "courses/student/certificates.html",
        {
            "certificates": certs,
            "paths": [p for p in paths if p["state"] != "none"],
            "no_exam": [p for p in paths if p["state"] == "none"],
            "recommendations": recommend_courses(request.user, limit=4),
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@student_required
def student_certificate_detail(request, pk):
    cert = get_object_or_404(
        Certificate.objects.select_related(
            "course", "course__instructor", "student"
        ),
        pk=pk,
        student=request.user,
    )
    return render(
        request,
        "courses/student/certificate_detail.html",
        {
            "certificate": cert,
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@student_required
def student_course_assistant(request, slug):
    course = get_object_or_404(
        Course.objects.select_related("category", "instructor").prefetch_related(
            "resources", "chapters"
        ),
        slug=slug,
        status=Course.Status.PUBLISHED,
        is_visible=True,
    )
    program = student_program(request.user)
    if course.level != program:
        messages.error(request, "Ce module n’est pas destiné à votre parcours.")
        return redirect("courses:student_dashboard")

    answer = None
    sources = []
    engine = None
    question = ""
    if request.method == "POST":
        question = (request.POST.get("question") or "").strip()
        if question:
            result = assistant_answer(course, question, program)
            answer = result["answer"]
            sources = result["sources"]
            engine = result.get("engine")
        else:
            messages.error(request, "Posez une question sur le contenu du cours.")

    chapters = []
    for ch in course.chapters.all():
        chapters.append(
            {
                "chapter": ch,
                "summary": ch.summary_for_level(program) or ch.summary,
            }
        )

    return render(
        request,
        "courses/student/course_assistant.html",
        {
            "course": course,
            "question": question,
            "answer": answer,
            "sources": sources,
            "engine": engine,
            "chapters": chapters,
            "prereq": prerequisites_status(request.user, course),
            "unread_notifications": _unread_count(request.user),
        },
    )


@login_required
@teacher_required
@require_POST
def back_generate_quiz(request, pk):
    course = _owned_course(request, pk)
    chapter = None
    chapter_id = request.POST.get("chapter")
    if chapter_id:
        chapter = CourseChapter.objects.filter(pk=chapter_id, course=course).first()
    from .llm import llm_configured

    try:
        n_questions = int(request.POST.get("n_questions") or 5)
    except (TypeError, ValueError):
        n_questions = 5
    n_questions = max(3, min(10, n_questions))
    quiz = generate_quiz_from_content(
        course, chapter=chapter, created_by=request.user, max_questions=n_questions
    )
    src = "IA (LLM)" if quiz.generation_source == "llm" else "heuristique (contenu)"
    messages.success(
        request,
        f"Quiz « {quiz.title} » généré ({src}) en brouillon — vérifiez puis publiez.",
    )
    if not llm_configured():
        messages.info(
            request,
            "Pour une génération LLM plus riche, définissez la variable d’environnement OPENAI_API_KEY.",
        )
    return redirect("courses:back_quiz_detail", pk=quiz.pk)


@login_required
@teacher_required
@require_POST
def back_generate_chapter_summary(request, pk):
    chapter = get_object_or_404(
        CourseChapter.objects.select_related("course"),
        pk=pk,
        course__instructor=request.user,
    )
    levels = [chapter.course.level]
    save_chapter_summaries(chapter, levels=levels)
    messages.success(request, f"Résumé généré pour « {chapter.title} ».")
    next_url = request.POST.get("next") or reverse(
        "courses:back_chapter_detail", args=[chapter.pk]
    )
    return redirect(next_url)


@login_required
@teacher_required
@require_POST
def back_send_deadline_reminders(request):
    n = send_deadline_reminders()
    messages.success(request, f"{n} notification(s) d’échéance envoyée(s).")
    return redirect("courses:back_dashboard")
