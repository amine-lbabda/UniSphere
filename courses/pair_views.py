"""
Espace binôme : après une proposition via le matching, les deux étudiants
partagent un espace de travail (Google Meet, discussion, tâches, séances
planifiées, notes et ressources partagées).

Seuls les deux membres du binôme peuvent ouvrir l'espace (404 sinon).
"""

import re
from datetime import timedelta
from datetime import timezone as dt_tz
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST

from .models import (
    Course,
    Notification,
    PairLink,
    PairMessage,
    PairSession,
    PairTask,
    StudyPair,
    UserProfile,
)
from .roles import student_required

MEET_RE = re.compile(r"^https://meet\.google\.com/[a-z0-9-]{3,}(\?.*)?$", re.I)


def _name(user):
    return user.get_full_name() or user.username


def _prefs(user):
    from .models import UserPreferences

    return UserPreferences.objects.filter(user=user).first()


def _notify(user, title, message, pair, level=Notification.Level.INFO, activity=False):
    """activity=True : notification d'activité, désactivable dans Paramètres."""
    if activity:
        prefs = _prefs(user)
        if prefs and (not prefs.notify_pair_activity or prefs.absence_active):
            return
    Notification.objects.create(
        recipient=user,
        title=title,
        message=message,
        level=level,
        link=reverse("courses:pair_space", args=[pair.pk]),
    )


def _get_pair(request, pk, active=False):
    pair = get_object_or_404(StudyPair.objects.select_related("inviter", "invitee"), pk=pk)
    if not pair.has_member(request.user):
        raise Http404
    if active and not pair.is_active:
        messages.error(request, "Cet espace n’est pas actif.")
        return None
    return pair


def _back(pair, anchor=""):
    return redirect(reverse("courses:pair_space", args=[pair.pk]) + anchor)


PRESENCE_SECONDS = 25  # la page interroge le serveur toutes les 5 s


def _presence_key(pair, user):
    return f"pair-presence:{pair.pk}:{user.pk}"


def _mark_present(pair, user):
    cache.set(_presence_key(pair, user), True, PRESENCE_SECONDS)


def _in_space(pair, user):
    """Le binôme a-t-il l'espace ouvert en ce moment ? (s'il accepte de le montrer)"""
    prefs = _prefs(user)
    if prefs and not prefs.show_presence:
        return False
    return bool(cache.get(_presence_key(pair, user)))


def _msg_json(m, me):
    return {
        "id": m.pk,
        "mine": m.author_id == me.pk,
        "author": _name(m.author),
        "text": m.text,
        "time": timezone.localtime(m.created_at).strftime("%d/%m %H:%M"),
    }


def _gcal_url(session, pair):
    start = session.starts_at
    end = start + timedelta(minutes=session.duration_minutes)
    fmt = "%Y%m%dT%H%M%SZ"
    details = f"Séance de binôme UniSphere : {_name(pair.inviter)} & {_name(pair.invitee)}"
    if pair.meet_link:
        details += f"\nGoogle Meet : {pair.meet_link}"
    params = {
        "action": "TEMPLATE",
        "text": f"UniSphere — {session.title}",
        "dates": f"{start.astimezone(dt_tz.utc).strftime(fmt)}/{end.astimezone(dt_tz.utc).strftime(fmt)}",
        "details": details,
    }
    if pair.meet_link:
        params["location"] = pair.meet_link
    return "https://calendar.google.com/calendar/render?" + urlencode(params)


# ─── Invitation (depuis le matching) ──────────────────────


@login_required
@student_required
@require_POST
def pair_invite(request, user_pk):
    peer = get_object_or_404(
        get_user_model(), pk=user_pk, profile__role=UserProfile.Role.STUDENT
    )
    if peer == request.user:
        raise Http404
    existing = StudyPair.between(request.user, peer)
    if existing:
        if existing.status == StudyPair.Status.PENDING and existing.invitee_id == request.user.pk:
            messages.info(request, f"{_name(peer)} vous a déjà invité(e) : répondez à son invitation.")
        else:
            messages.info(request, f"Un espace binôme existe déjà avec {_name(peer)}.")
        return _back(existing)

    peer_prefs = _prefs(peer)
    if peer_prefs and peer_prefs.absence_active:
        messages.info(
            request,
            f"{_name(peer)} est absent(e) jusqu’au {peer_prefs.absence_until:%d/%m/%Y}. "
            "Réessayez à son retour.",
        )
        return redirect("courses:student_matching")
    if peer_prefs and not peer_prefs.accept_pair_invites:
        messages.info(
            request,
            f"{_name(peer)} n’accepte pas de nouvelles invitations de binôme pour le moment.",
        )
        return redirect("courses:student_matching")

    pair = StudyPair.objects.create(
        inviter=request.user,
        invitee=peer,
        message=(request.POST.get("message") or "").strip()[:300],
    )
    me = _name(request.user)
    _notify(
        peer,
        f"🤝 {me} souhaite travailler avec vous",
        pair.message
        or f"{me} vous a trouvé(e) via le matching UniSphere et propose de former un binôme. "
        "Ouvrez l’espace binôme pour accepter ou refuser.",
        pair,
    )
    messages.success(request, f"Invitation envoyée à {_name(peer)}. Votre espace binôme est prêt.")
    return _back(pair)


@login_required
@student_required
@require_POST
def pair_respond(request, pk):
    pair = _get_pair(request, pk)
    if pair.status != StudyPair.Status.PENDING or pair.invitee_id != request.user.pk:
        raise Http404
    me = _name(request.user)
    if request.POST.get("action") == "accept":
        pair.status = StudyPair.Status.ACCEPTED
        pair.accepted_at = timezone.now()
        pair.save(update_fields=["status", "accepted_at"])
        _notify(
            pair.inviter,
            f"✅ {me} a accepté votre binôme",
            "Votre espace de travail commun est ouvert : Google Meet, discussion, tâches et séances.",
            pair,
            level=Notification.Level.SUCCESS,
        )
        messages.success(request, "Binôme accepté 🎉 Bienvenue dans votre espace commun.")
        return _back(pair)
    pair.status = StudyPair.Status.DECLINED
    pair.save(update_fields=["status"])
    _notify(pair.inviter, f"{me} a décliné votre invitation", "Vous pouvez proposer un autre binôme depuis le matching.", pair)
    messages.info(request, "Invitation déclinée.")
    return redirect("courses:pair_list")


@login_required
@student_required
@require_POST
def pair_end(request, pk):
    pair = _get_pair(request, pk)
    if pair.status not in (StudyPair.Status.PENDING, StudyPair.Status.ACCEPTED):
        raise Http404
    pair.status = StudyPair.Status.ENDED
    pair.save(update_fields=["status"])
    _notify(
        pair.partner_of(request.user),
        f"{_name(request.user)} a mis fin au binôme",
        "L’espace reste consultable en lecture seule.",
        pair,
    )
    messages.info(request, "Binôme terminé. L’espace reste consultable en lecture seule.")
    return redirect("courses:pair_list")


# ─── Pages ────────────────────────────────────────────────


@login_required
@student_required
def pair_list(request):
    pairs = StudyPair.for_user(request.user).select_related("inviter", "invitee")
    rows = [{"pair": p, "partner": p.partner_of(request.user)} for p in pairs]
    return render(request, "courses/student/pairs.html", {"rows": rows})



@login_required
@student_required
def pair_space(request, pk):
    pair = _get_pair(request, pk)
    me = request.user
    partner = pair.partner_of(me)
    _mark_present(pair, me)
    now = timezone.now()
    sessions = list(pair.sessions.all())
    for s in sessions:
        s.gcal = _gcal_url(s, pair)
        s.past = s.starts_at + timedelta(minutes=s.duration_minutes) < now
        s.live = s.starts_at <= now and not s.past
    tasks = list(pair.tasks.select_related("assigned_to"))
    done = sum(t.done for t in tasks)
    common = Course.objects.filter(enrollments__student=me).filter(
        enrollments__student=partner
    ).distinct()[:12]
    chat = list(pair.chat.select_related("author").order_by("-created_at")[:50])[::-1]
    return render(
        request,
        "courses/student/pair_space.html",
        {
            "pair": pair,
            "partner": partner,
            "partner_profile": getattr(partner, "profile", None),
            "me_profile": getattr(me, "profile", None),
            "partner_online": _in_space(pair, partner),
            "partner_prefs": _prefs(partner),
            "can_respond": pair.status == StudyPair.Status.PENDING and pair.invitee_id == me.pk,
            "waiting": pair.status == StudyPair.Status.PENDING and pair.inviter_id == me.pk,
            "active": pair.is_active,
            "chat": chat,
            "last_msg_id": chat[-1].pk if chat else 0,
            "tasks": tasks,
            "tasks_done": done,
            "tasks_pct": round(100 * done / len(tasks)) if tasks else 0,
            "upcoming": [s for s in sessions if not s.past],
            "past_sessions": [s for s in sessions if s.past][-5:],
            "links": pair.links.select_related("added_by"),
            "common_courses": common,
            "members": pair.members(),
        },
    )


# ─── Google Meet ──────────────────────────────────────────


@login_required
@student_required
@require_POST
def pair_meet(request, pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return _back(get_object_or_404(StudyPair, pk=pk))
    link = (request.POST.get("meet_link") or "").strip()
    if request.POST.get("action") == "clear":
        pair.meet_link = ""
        pair.save(update_fields=["meet_link"])
        messages.info(request, "Lien Google Meet retiré.")
        return _back(pair, "#meet")
    if not MEET_RE.match(link):
        messages.error(
            request,
            "Lien invalide : collez l’adresse de la réunion, du type https://meet.google.com/abc-defg-hij",
        )
        return _back(pair, "#meet")
    pair.meet_link = link
    pair.save(update_fields=["meet_link"])
    _notify(
        pair.partner_of(request.user),
        f"🎥 {_name(request.user)} a lancé une réunion Google Meet",
        "Rejoignez-la depuis votre espace binôme.",
        pair,
        activity=True,
    )
    messages.success(request, "Lien Google Meet partagé avec votre binôme ✅")
    return _back(pair, "#meet")


# ─── Discussion ───────────────────────────────────────────


@login_required
@student_required
def pair_chat(request, pk):
    pair = _get_pair(request, pk)
    if request.method == "POST":
        if not pair.is_active:
            return JsonResponse({"ok": False, "error": "Espace inactif."}, status=400)
        text = (request.POST.get("text") or "").strip()[:1000]
        if text:
            PairMessage.objects.create(pair=pair, author=request.user, text=text)
    try:
        after = int(request.GET.get("after") or request.POST.get("after") or 0)
    except ValueError:
        after = 0
    _mark_present(pair, request.user)
    msgs = pair.chat.select_related("author").filter(pk__gt=after)[:100]
    return JsonResponse(
        {
            "ok": True,
            "messages": [_msg_json(m, request.user) for m in msgs],
            "partner_online": _in_space(pair, pair.partner_of(request.user)),
        }
    )


# ─── Tâches ───────────────────────────────────────────────


@login_required
@student_required
@require_POST
def pair_task_add(request, pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return _back(get_object_or_404(StudyPair, pk=pk))
    title = (request.POST.get("title") or "").strip()[:200]
    if not title:
        messages.error(request, "Donnez un titre à la tâche.")
        return _back(pair, "#tasks")
    assigned = None
    try:
        who = int(request.POST.get("assigned_to") or 0)
    except ValueError:
        who = 0
    if who in (pair.inviter_id, pair.invitee_id):
        assigned = pair.inviter if who == pair.inviter_id else pair.invitee
    PairTask.objects.create(
        pair=pair,
        title=title,
        assigned_to=assigned,
        due_date=parse_date(request.POST.get("due_date") or "") or None,
        created_by=request.user,
    )
    if assigned and assigned != request.user:
        _notify(assigned, f"📌 Nouvelle tâche : {title}", f"Assignée par {_name(request.user)}.", pair, activity=True)
    return _back(pair, "#tasks")


@login_required
@student_required
@require_POST
def pair_task_action(request, pk, task_pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return _back(get_object_or_404(StudyPair, pk=pk))
    task = get_object_or_404(PairTask, pk=task_pk, pair=pair)
    if request.POST.get("action") == "delete":
        task.delete()
    else:
        task.done = not task.done
        task.save(update_fields=["done"])
    return _back(pair, "#tasks")


# ─── Séances planifiées ───────────────────────────────────


@login_required
@student_required
@require_POST
def pair_session_add(request, pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return _back(get_object_or_404(StudyPair, pk=pk))
    title = (request.POST.get("title") or "").strip()[:150] or "Séance de travail"
    starts = parse_datetime(request.POST.get("starts_at") or "")
    if starts is None:
        messages.error(request, "Choisissez la date et l’heure de la séance.")
        return _back(pair, "#sessions")
    if timezone.is_naive(starts):
        starts = timezone.make_aware(starts)
    if starts < timezone.now() - timedelta(minutes=5):
        messages.error(request, "La séance doit être dans le futur.")
        return _back(pair, "#sessions")
    try:
        duration = max(15, min(480, int(request.POST.get("duration") or 60)))
    except ValueError:
        duration = 60
    PairSession.objects.create(
        pair=pair, title=title, starts_at=starts, duration_minutes=duration,
        created_by=request.user,
    )
    when = timezone.localtime(starts).strftime("%d/%m/%Y à %H:%M")
    _notify(
        pair.partner_of(request.user),
        f"📅 Séance planifiée : {title}",
        f"{_name(request.user)} propose une séance le {when} ({duration} min).",
        pair,
        level=Notification.Level.DEADLINE,
        activity=True,
    )
    messages.success(request, f"Séance planifiée le {when}. Votre binôme a été prévenu(e).")
    return _back(pair, "#sessions")


@login_required
@student_required
@require_POST
def pair_session_delete(request, pk, session_pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return _back(get_object_or_404(StudyPair, pk=pk))
    get_object_or_404(PairSession, pk=session_pk, pair=pair).delete()
    return _back(pair, "#sessions")


# ─── Notes et ressources partagées ────────────────────────


@login_required
@student_required
@require_POST
def pair_notes(request, pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return JsonResponse({"ok": False, "error": "Espace inactif."}, status=400)
    pair.notes = (request.POST.get("notes") or "")[:20000]
    pair.notes_updated_by = request.user
    pair.notes_updated_at = timezone.now()
    pair.save(update_fields=["notes", "notes_updated_by", "notes_updated_at"])
    stamp = timezone.localtime(pair.notes_updated_at).strftime("%d/%m %H:%M")
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True, "saved": f"Enregistré par vous à {stamp}"})
    messages.success(request, "Notes enregistrées.")
    return _back(pair, "#notes")


@login_required
@student_required
@require_POST
def pair_link_add(request, pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return _back(get_object_or_404(StudyPair, pk=pk))
    url = (request.POST.get("url") or "").strip()
    title = (request.POST.get("title") or "").strip()[:150]
    if not url.lower().startswith(("http://", "https://")):
        messages.error(request, "Le lien doit commencer par http:// ou https://")
        return _back(pair, "#links")
    PairLink.objects.create(pair=pair, title=title or url[:150], url=url[:200], added_by=request.user)
    return _back(pair, "#links")


@login_required
@student_required
@require_POST
def pair_link_delete(request, pk, link_pk):
    pair = _get_pair(request, pk, active=True)
    if pair is None:
        return _back(get_object_or_404(StudyPair, pk=pk))
    get_object_or_404(PairLink, pk=link_pk, pair=pair).delete()
    return _back(pair, "#links")
