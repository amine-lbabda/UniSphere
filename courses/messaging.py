"""
Messagerie UniSphere : conversations privées étudiant ↔ enseignant.

Règles :
- un étudiant n’écrit qu’à SES enseignants (ceux de « Mes enseignants ») ;
- un enseignant voit les conversations ouvertes avec lui et y répond ;
- seuls les deux participants lisent un fil et ses pièces jointes
  (fichiers servis par une vue contrôlée, jamais par une URL publique) ;
- « lu » vient des horodatages réels de lecture, pas d’un statut inventé.
"""

from datetime import timedelta

from django.contrib import messages as flash
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import Conversation, Enrollment, Message, Notification, UserProfile
from .roles import get_profile

MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
MAX_BODY_CHARS = 4000
FILE_EXT = {
    "pdf", "ppt", "pptx", "odp", "key", "doc", "docx", "odt", "rtf", "txt", "md",
    "xls", "xlsx", "ods", "csv", "zip", "rar", "7z", "py", "ipynb", "java", "c", "cpp", "sql",
    "png", "jpg", "jpeg", "gif", "webp",
    "mp3", "m4a", "wav", "ogg", "oga", "webm", "mp4", "mov",
}
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp"}
ACCEPT_ATTR = ",".join(f".{e}" for e in sorted(FILE_EXT))


# ─── Rôles et droits ────────────────────────────────────────────────────
def _role(user):
    profile = get_profile(user)
    if user.is_superuser or (profile and profile.role == UserProfile.Role.ADMIN):
        return "admin"
    return profile.role if profile else None


def student_teacher_coats(student):
    """Les enseignants de l’étudiant, tels qu’affichés dans « Mes enseignants »."""
    from .control_center import student_teachers

    return {c["pk"]: c for c in student_teachers(student)["coats"]}


def _conversation_for(user, pk):
    conv = get_object_or_404(
        Conversation.objects.select_related("student", "teacher", "student__profile", "teacher__profile"),
        pk=pk,
    )
    if user.pk not in (conv.student_id, conv.teacher_id):
        raise Http404("Conversation introuvable")
    return conv


def _unread_q(user):
    """Messages reçus que `user` n’a pas encore lus (sur ses deux rôles possibles)."""
    as_student = Q(conversation__student=user) & (
        Q(conversation__student_last_read__isnull=True) | Q(created_at__gt=F("conversation__student_last_read"))
    )
    as_teacher = Q(conversation__teacher=user) & (
        Q(conversation__teacher_last_read__isnull=True) | Q(created_at__gt=F("conversation__teacher_last_read"))
    )
    return (as_student | as_teacher) & ~Q(sender=user)


def unread_message_count(user):
    if not user.is_authenticated:
        return 0
    return Message.objects.filter(_unread_q(user)).count()


# ─── Mise en forme ──────────────────────────────────────────────────────
def _initials(u):
    full = (u.get_full_name() or u.username).split()
    return "".join(p[0] for p in full[:2]).upper() or "?"


def _person(u):
    profile = getattr(u, "profile", None)
    return {
        "pk": u.pk,
        "name": u.get_full_name() or u.username,
        "initials": _initials(u),
        "photo_url": getattr(profile, "photo_url", "") if profile else "",
    }


def _day_label(dt):
    d = timezone.localtime(dt).date()
    today = timezone.localdate()
    if d == today:
        return "Aujourd’hui"
    if d == today - timedelta(days=1):
        return "Hier"
    from django.utils.formats import date_format

    return date_format(d, "l j F" if d.year == today.year else "j F Y").capitalize()


def _decorate(msgs, me, other_last_read, prev=None):
    """Ajoute séparateurs de jour, côté (moi / l’autre) et accusé de lecture réel."""
    prev_day = timezone.localtime(prev.created_at).date() if prev else None
    out = []
    for m in msgs:
        day = timezone.localtime(m.created_at).date()
        m.day_label = _day_label(m.created_at) if day != prev_day else ""
        prev_day = day
        m.mine = m.sender_id == me.pk
        m.seen = bool(m.mine and other_last_read and other_last_read >= m.created_at)
        m.file_url = reverse("courses:message_attachment", args=[m.pk]) if m.attachment else ""
        out.append(m)
    return out


def _preview(m):
    if m is None:
        return ""
    if m.kind == Message.Kind.VOICE:
        return "Message vocal"
    if m.attachment and not m.body:
        return f"Pièce jointe · {m.attachment_name}"
    return m.body


def _conversation_rows(user, role):
    qs = (
        Conversation.objects.filter(**({"student": user} if role == "student" else {"teacher": user}))
        .select_related("student", "teacher", "student__profile", "teacher__profile")
        .annotate(unread=Count("messages", filter=Q(messages__in=Message.objects.filter(_unread_q(user)))))
        .order_by(F("last_message_at").desc(nulls_last=True), "-created_at")
    )
    rows = []
    for c in qs:
        last = c.messages.order_by("-created_at", "-pk").first()
        other = c.other(user)
        rows.append({
            "conv": c,
            "person": _person(other),
            "last": last,
            "preview": _preview(last),
            "mine_last": bool(last and last.sender_id == user.pk),
            "unread": c.unread,
            "url": reverse("courses:messages_thread", args=[c.pk]),
        })
    return rows


def _counterpart_panel(user, role, other, coats=None):
    """Panneau de droite : uniquement des données réelles du contact."""
    profile = getattr(other, "profile", None)
    panel = {"person": _person(other), "email": other.email, "role_label": profile.get_role_display() if profile else ""}
    if role == "student":
        coat = (coats or {}).get(other.pk)
        panel["modules"] = [m["course"] for m in coat["modules"]] if coat else []
        panel["subtitle"] = ", ".join(m.code for m in panel["modules"][:3]) or "Affecté à votre classe"
    else:
        panel["level"] = getattr(profile, "academic_level", "") if profile else ""
        panel["level_label"] = profile.get_academic_level_display() if profile and profile.academic_level else ""
        panel["modules"] = [
            e.course for e in Enrollment.objects.filter(student=other, course__instructor=user)
            .select_related("course").order_by("course__code")
        ]
        panel["subtitle"] = panel["level_label"] or panel["level"]
    return panel


def _notify_recipient(conv, sender, recipient, link):
    # Une seule note non lue par conversation : pas de déluge à chaque message.
    if Notification.objects.filter(recipient=recipient, link=link, is_read=False, kind="message").exists():
        return
    Notification.objects.create(
        recipient=recipient,
        title=f"Nouveau message — {sender.get_full_name() or sender.username}",
        message="Ouvrez la messagerie pour lire et répondre.",
        link=link,
        kind="message",
    )


# ─── Pages ─────────────────────────────────────────────────────────────
def _layout(user):
    from .views import _role_layout

    return _role_layout(user)


def _messaging_role_or_redirect(request):
    role = _role(request.user)
    if role not in ("student", "teacher"):
        flash.info(request, "La messagerie relie les étudiants à leurs enseignants.")
        return None, redirect("courses:role_home")
    return role, None


@login_required
def messages_inbox(request):
    role, resp = _messaging_role_or_redirect(request)
    if resp:
        return resp
    rows = _conversation_rows(request.user, role)
    if rows and "liste" not in request.GET:
        # Ouvre directement la conversation la plus récente (« ?liste » garde la liste seule, sur mobile).
        return redirect(rows[0]["url"])
    return _render_app(request, role, rows, conv=None, other=None)


@login_required
def messages_with_teacher(request, teacher_pk):
    """Étudiant : ouvre (ou prépare) la conversation avec l’un de ses enseignants."""
    role, resp = _messaging_role_or_redirect(request)
    if resp:
        return resp
    if role != "student":
        raise Http404
    coats = student_teacher_coats(request.user)
    if teacher_pk not in coats:
        raise Http404("Cet enseignant n’enseigne pas dans votre classe")
    conv = Conversation.objects.filter(student=request.user, teacher_id=teacher_pk).first()
    if conv:
        return redirect("courses:messages_thread", pk=conv.pk)
    other = get_user_model().objects.select_related("profile").get(pk=teacher_pk)
    rows = _conversation_rows(request.user, role)
    return _render_app(request, role, rows, conv=None, other=other, coats=coats)


@login_required
def messages_thread(request, pk):
    role, resp = _messaging_role_or_redirect(request)
    if resp:
        return resp
    conv = _conversation_for(request.user, pk)
    conv.mark_read(request.user, timezone.now())
    rows = _conversation_rows(request.user, role)
    coats = student_teacher_coats(request.user) if role == "student" else None
    return _render_app(request, role, rows, conv=conv, other=conv.other(request.user), coats=coats)


def _render_app(request, role, rows, conv, other, coats=None):
    user = request.user
    thread, shared, can_send = [], [], False
    panel = _counterpart_panel(user, role, other, coats) if other else None
    if conv:
        msgs = list(conv.messages.select_related("sender"))
        thread = _decorate(msgs, user, conv.last_read_for(other))
        shared = [m for m in reversed(thread) if m.attachment][:8]
        can_send = role == "teacher" or (coats is not None and conv.teacher_id in coats)
        send_url = reverse("courses:messages_send", args=[conv.pk])
    elif other:
        can_send = True
        send_url = reverse("courses:messages_start", args=[other.pk])
    else:
        send_url = ""
    starters = []
    if role == "student":
        coats = coats if coats is not None else student_teacher_coats(user)
        talking = {r["person"]["pk"] for r in rows}
        starters = [
            {"person": {"pk": c["pk"], "name": c["name"], "initials": c["initials"], "photo_url": c["photo_url"]},
             "subtitle": ", ".join(m["course"].code for m in c["modules"][:2]) or "Affecté à votre classe",
             "url": reverse("courses:messages_with_teacher", args=[c["pk"]])}
            for c in coats.values() if c["pk"] not in talking
        ]
    return render(request, "courses/shared/messages.html", {
        "layout": _layout(user),
        "role": role,
        "rows": rows,
        "starters": starters,
        "conv": conv,
        "other": other,
        "panel": panel,
        "thread": thread,
        "shared": shared,
        "can_send": can_send,
        "send_url": send_url,
        "poll_url": reverse("courses:messages_poll", args=[conv.pk]) if conv else "",
        "last_id": thread[-1].pk if thread else 0,
        "accept": ACCEPT_ATTR,
        "max_mb": MAX_ATTACHMENT_BYTES // (1024 * 1024),
        "unread_total": sum(r["unread"] for r in rows),
    })


# ─── Envoi, réception, pièces jointes ───────────────────────────────────
def _wants_json(request):
    return request.headers.get("X-Requested-With") == "fetch"


def _create_message(request, conv):
    body = (request.POST.get("body") or "").strip()[:MAX_BODY_CHARS]
    upload = request.FILES.get("attachment")
    is_voice = request.POST.get("voice") == "1"
    if not body and not upload:
        return None, "Écrivez un message ou joignez un fichier."
    msg = Message(conversation=conv, sender=request.user, body=body, kind=Message.Kind.TEXT)
    if upload:
        name = upload.name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:200]
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if upload.size > MAX_ATTACHMENT_BYTES:
            return None, f"Fichier trop lourd (maximum {MAX_ATTACHMENT_BYTES // (1024 * 1024)} Mo)."
        if ext not in FILE_EXT:
            return None, "Ce type de fichier n’est pas accepté."
        msg.attachment = upload
        msg.attachment_name = name
        msg.attachment_size = upload.size
        if is_voice and ext in {"webm", "ogg", "oga", "m4a", "mp4", "mp3", "wav"}:
            msg.kind = Message.Kind.VOICE
            try:
                msg.duration_seconds = max(0, min(int(float(request.POST.get("duration") or 0)), 3600))
            except ValueError:
                msg.duration_seconds = None
        elif ext in IMAGE_EXT:
            msg.kind = Message.Kind.IMAGE
        else:
            msg.kind = Message.Kind.FILE
    msg.save()
    now = msg.created_at
    Conversation.objects.filter(pk=conv.pk).update(last_message_at=now)
    conv.mark_read(request.user, now)
    recipient = conv.other(request.user)
    _notify_recipient(conv, request.user, recipient, reverse("courses:messages_thread", args=[conv.pk]))
    return msg, ""


def _send_response(request, conv, msg, error):
    if _wants_json(request):
        if error:
            return JsonResponse({"ok": False, "error": error}, status=400)
        prev = conv.messages.filter(Q(created_at__lt=msg.created_at) | Q(created_at=msg.created_at, pk__lt=msg.pk)).order_by("-created_at", "-pk").first()
        [m] = _decorate([msg], request.user, conv.last_read_for(conv.other(request.user)), prev=prev)
        html = render_to_string("partials/messages/message.html", {"m": m}, request=request)
        return JsonResponse({"ok": True, "id": msg.pk, "html": html,
                             "thread_url": reverse("courses:messages_thread", args=[conv.pk])})
    if error:
        flash.error(request, error)
    return redirect("courses:messages_thread", pk=conv.pk)


@login_required
@require_POST
def messages_send(request, pk):
    role, resp = _messaging_role_or_redirect(request)
    if resp:
        return resp
    conv = _conversation_for(request.user, pk)
    if role == "student" and conv.teacher_id not in student_teacher_coats(request.user):
        error = "Cet enseignant n’enseigne plus dans votre classe : la conversation est en lecture seule."
        return _send_response(request, conv, None, error)
    msg, error = _create_message(request, conv)
    return _send_response(request, conv, msg, error)


@login_required
@require_POST
def messages_start(request, teacher_pk):
    """Premier message d’un étudiant à l’un de ses enseignants : crée le fil."""
    role, resp = _messaging_role_or_redirect(request)
    if resp:
        return resp
    if role != "student" or teacher_pk not in student_teacher_coats(request.user):
        raise Http404
    if not (request.POST.get("body") or "").strip() and not request.FILES.get("attachment"):
        error = "Écrivez un message ou joignez un fichier."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": error}, status=400)
        flash.error(request, error)
        return redirect("courses:messages_with_teacher", teacher_pk=teacher_pk)
    conv, _ = Conversation.objects.get_or_create(student=request.user, teacher_id=teacher_pk)
    msg, error = _create_message(request, conv)
    return _send_response(request, conv, msg, error)


@login_required
@require_GET
def messages_poll(request, pk):
    """Nouveaux messages depuis `after` + accusés de lecture de mes messages."""
    conv = _conversation_for(request.user, pk)
    try:
        after = int(request.GET.get("after") or 0)
    except ValueError:
        after = 0
    prev = conv.messages.filter(pk=after).first() if after else None
    new = list(conv.messages.filter(pk__gt=after).select_related("sender"))
    if new:
        conv.mark_read(request.user, timezone.now())
    other_read = conv.last_read_for(conv.other(request.user))
    decorated = _decorate(new, request.user, other_read, prev=prev)
    html = "".join(render_to_string("partials/messages/message.html", {"m": m}, request=request) for m in decorated)
    return JsonResponse({
        "html": html,
        "last_id": new[-1].pk if new else after,
        "seen_until": other_read.isoformat() if other_read else None,
    })


@login_required
def message_attachment(request, pk):
    msg = get_object_or_404(Message.objects.select_related("conversation"), pk=pk)
    if request.user.pk not in (msg.conversation.student_id, msg.conversation.teacher_id) or not msg.attachment:
        raise Http404
    try:
        handle = msg.attachment.open("rb")
    except FileNotFoundError:
        raise Http404("Fichier introuvable")
    inline = msg.kind in (Message.Kind.VOICE, Message.Kind.IMAGE) or msg.extension in ("pdf", "mp4", "mp3", "webm")
    return FileResponse(handle, as_attachment=not inline, filename=msg.attachment_name or "piece-jointe")
