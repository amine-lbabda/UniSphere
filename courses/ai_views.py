"""Atelier IA : tuteur (questions + captures / PDF) et résumés (chapitre ou fichier)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import ai_studio
from .ai_files import ACCEPT, MAX_UPLOAD_MB, classify_upload, extract_pdf_text, image_data_url, read_text_file
from .llm import llm_configured
from .models import AiConversation, AiMessage, AiSummary, CourseChapter, UserProfile
from .programs import PROGRAM_LABELS
from .roles import user_is_admin, user_is_teacher


def _layout(user):
    if user_is_admin(user):
        return "layouts/admin.html"
    if user_is_teacher(user):
        return "layouts/teacher.html"
    return "layouts/student.html"


def _level_label(user):
    if user_is_teacher(user):
        return "enseignant (réponses de niveau expert, utilisables en cours)"
    level = getattr(UserProfile.objects.filter(user=user).first(), "academic_level", "")
    return PROGRAM_LABELS.get(level, level)


def _wants_json(request):
    return request.headers.get("x-requested-with") == "fetch" or "application/json" in request.headers.get("accept", "")


# ─── Tuteur ─────────────────────────────────────────────────────────────


@login_required
def ai_tutor(request, pk=None):
    conversation = None
    if pk is not None:
        conversation = get_object_or_404(AiConversation, pk=pk, user=request.user)
    courses = ai_studio.courses_for(request.user).order_by("level", "code")
    return render(request, "courses/ai/tutor.html", {
        "layout": _layout(request.user),
        "conversation": conversation,
        "thread": conversation.messages.all() if conversation else [],
        "conversations": AiConversation.objects.filter(user=request.user)[:30],
        "courses": courses,
        "preset_course": request.GET.get("module", ""),
        "modes": AiConversation.Mode.choices,
        "ai_ready": llm_configured(),
        "accept": ACCEPT,
        "max_mb": MAX_UPLOAD_MB,
        "quota_left": ai_studio.tutor_quota_left(request.user),
    })


@login_required
@require_POST
def ai_tutor_send(request):
    user = request.user
    text = (request.POST.get("message") or "").strip()[:6000]
    upload = request.FILES.get("attachment")

    def fail(msg, status=400):
        if _wants_json(request):
            return JsonResponse({"error": msg}, status=status)
        messages.error(request, msg)
        return redirect(request.POST.get("next") or reverse("courses:ai_tutor"))

    if not text and not upload:
        return fail("Écrivez une question ou joignez une capture / un PDF.")
    if ai_studio.tutor_quota_left(user) <= 0:
        return fail(f"Limite atteinte : {ai_studio.TUTOR_HOURLY_LIMIT} questions par heure. Réessayez un peu plus tard.", 429)

    kind = ""
    if upload:
        try:
            kind = classify_upload(upload)
        except ValidationError as exc:
            return fail(exc.messages[0])

    conv_id = request.POST.get("conversation")
    if conv_id:
        conversation = get_object_or_404(AiConversation, pk=conv_id, user=user)
    else:
        course = None
        if request.POST.get("course"):
            course = ai_studio.courses_for(user).filter(pk=request.POST["course"]).first()
        conversation = AiConversation.objects.create(
            user=user, course=course, title=ai_studio.conversation_title(text, upload.name if upload else ""),
        )
    mode = request.POST.get("mode")
    if mode in AiConversation.Mode.values and mode != conversation.mode:
        conversation.mode = mode
        conversation.save(update_fields=["mode", "updated_at"])

    msg = AiMessage(conversation=conversation, role=AiMessage.Role.USER, content=text)
    image_url = ""
    if upload:
        msg.attachment_name = upload.name[:200]
        msg.attachment_kind = kind
        if kind == "pdf":
            msg.extracted_text, _ = extract_pdf_text(upload)
        elif kind == "text":
            msg.extracted_text = read_text_file(upload)
        else:
            image_url = image_data_url(upload)
        upload.seek(0)
        msg.attachment = upload
    msg.save()

    if kind == "pdf" and not msg.extracted_text and llm_configured():
        answer, engine = (
            f"Je n’ai trouvé aucun texte dans « {msg.attachment_name} » : c’est probablement un PDF scanné. "
            "Envoyez une capture (image) de l’exercice et je pourrai la lire.",
            "error",
        )
    else:
        answer, engine = ai_studio.tutor_reply(conversation, msg, image_url=image_url, level_label=_level_label(user))
    reply = AiMessage.objects.create(conversation=conversation, role=AiMessage.Role.ASSISTANT, content=answer, engine=engine)
    conversation.save(update_fields=["updated_at"])

    if _wants_json(request):
        html = render_to_string("courses/ai/_messages.html", {"thread": [msg, reply]}, request=request)
        return JsonResponse({
            "conversation": conversation.pk,
            "url": reverse("courses:ai_tutor_thread", args=[conversation.pk]),
            "title": conversation.title,
            "html": html,
            "quota_left": ai_studio.tutor_quota_left(user),
        })
    return redirect("courses:ai_tutor_thread", pk=conversation.pk)


@login_required
@require_POST
def ai_tutor_delete(request, pk):
    get_object_or_404(AiConversation, pk=pk, user=request.user).delete()
    messages.success(request, "Conversation supprimée.")
    return redirect("courses:ai_tutor")


@login_required
def ai_attachment(request, pk):
    msg = get_object_or_404(AiMessage, pk=pk, conversation__user=request.user)
    if not msg.attachment:
        raise Http404
    return FileResponse(msg.attachment.open("rb"), filename=msg.attachment_name or None,
                        as_attachment=msg.attachment_kind != "image")


# ─── Résumés ────────────────────────────────────────────────────────────


@login_required
def ai_summaries(request):
    user = request.user
    chapters = ai_studio.chapters_for(user)
    if request.method == "POST":
        fmt = request.POST.get("fmt") if request.POST.get("fmt") in AiSummary.Format.values else AiSummary.Format.SHEET
        length = request.POST.get("length") if request.POST.get("length") in AiSummary.Length.values else AiSummary.Length.STANDARD
        source = request.POST.get("source")
        summary = AiSummary(owner=user, fmt=fmt, length=length)
        image_url = ""
        if source == "chapter":
            chapter = chapters.filter(pk=request.POST.get("chapter") or 0).first()
            if chapter is None:
                messages.error(request, "Choisissez un chapitre de vos modules.")
                return redirect("courses:ai_summaries")
            text, note = ai_studio.chapter_source(chapter)
            summary.source_kind = AiSummary.Source.CHAPTER
            summary.chapter, summary.course = chapter, chapter.course
            summary.source_name = f"{chapter.course.code} · {chapter.title}"[:200]
            title = chapter.title
        else:
            upload = request.FILES.get("file")
            if not upload:
                messages.error(request, "Importez un PDF (ou une image, un texte) à résumer.")
                return redirect("courses:ai_summaries")
            try:
                kind = classify_upload(upload)
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
                return redirect("courses:ai_summaries")
            note = ""
            if kind == "pdf":
                text, pages = extract_pdf_text(upload)
                note = f"{pages} page{'s' if pages != 1 else ''} lue{'s' if pages != 1 else ''}"
                if not text:
                    messages.error(request, "Ce PDF ne contient pas de texte lisible (PDF scanné ?). "
                                            "Importez plutôt une capture des pages.")
                    return redirect("courses:ai_summaries")
            elif kind == "text":
                text = read_text_file(upload)
            else:
                if not llm_configured():
                    messages.error(request, "Résumer une image demande l’IA (clé OPENAI_API_KEY non configurée).")
                    return redirect("courses:ai_summaries")
                text, image_url = "", image_data_url(upload)
            upload.seek(0)
            summary.source_kind = AiSummary.Source.FILE
            summary.source_file = upload
            summary.source_name = upload.name[:200]
            title = upload.name.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")[:150]
        data, engine, coverage = ai_studio.summarize(text, title=title, length=length, image_url=image_url)
        if not data["sections"]:
            messages.error(request, coverage or "La source ne contient pas assez de texte pour un résumé.")
            return redirect("courses:ai_summaries")
        summary.data, summary.engine, summary.title = data, engine, data["title"][:200]
        summary.coverage = " · ".join(x for x in (note, coverage) if x)[:240]
        summary.save()
        if fmt == AiSummary.Format.PDF:
            messages.success(request, "Résumé prêt : le PDF se télécharge depuis cette page.")
        return redirect("courses:ai_summary_detail", pk=summary.pk)

    preset = request.GET.get("chapitre", "")
    return render(request, "courses/ai/summaries.html", {
        "layout": _layout(user),
        "chapters": chapters,
        "preset_chapter": preset,
        "formats": AiSummary.Format.choices,
        "lengths": AiSummary.Length.choices,
        "summaries": AiSummary.objects.filter(owner=user).select_related("chapter")[:40],
        "ai_ready": llm_configured(),
        "accept": ACCEPT,
        "max_mb": MAX_UPLOAD_MB,
    })


@login_required
def ai_summary_detail(request, pk):
    summary = get_object_or_404(AiSummary, pk=pk, owner=request.user)
    view = request.GET.get("vue") or summary.fmt
    if view not in AiSummary.Format.values:
        view = summary.fmt
    can_publish = bool(
        summary.chapter_id and user_is_teacher(request.user)
        and (summary.chapter.course.instructor_id == request.user.pk or user_is_admin(request.user))
    )
    return render(request, "courses/ai/summary_detail.html", {
        "layout": _layout(request.user),
        "summary": summary,
        "data": summary.data,
        "view": view,
        "formats": AiSummary.Format.choices,
        "can_publish": can_publish,
    })


@login_required
def ai_summary_pdf(request, pk):
    summary = get_object_or_404(AiSummary, pk=pk, owner=request.user)
    pdf = ai_studio.summary_pdf(summary)
    name = "".join(c if c.isalnum() or c in " -_" else "_" for c in summary.title)[:60].strip() or "resume"
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="Resume - {name}.pdf"'
    return resp


@login_required
@require_POST
def ai_summary_delete(request, pk):
    get_object_or_404(AiSummary, pk=pk, owner=request.user).delete()
    messages.success(request, "Résumé supprimé.")
    return redirect("courses:ai_summaries")


@login_required
@require_POST
def ai_summary_publish(request, pk):
    """Enseignant : publier le résumé comme résumé officiel du chapitre (visible par la classe)."""
    summary = get_object_or_404(AiSummary, pk=pk, owner=request.user, chapter__isnull=False)
    chapter = get_object_or_404(CourseChapter, pk=summary.chapter_id)
    if not (user_is_admin(request.user) or chapter.course.instructor_id == request.user.pk):
        raise Http404
    text = ai_studio.summary_as_text(summary.data)
    chapter.summary = text
    by_level = dict(chapter.summary_by_level or {})
    by_level[chapter.course.level] = text
    chapter.summary_by_level = by_level
    chapter.save(update_fields=["summary", "summary_by_level"])
    messages.success(request, f"Résumé publié pour le chapitre « {chapter.title} » : vos étudiants le voient.")
    return redirect("courses:ai_summary_detail", pk=summary.pk)
