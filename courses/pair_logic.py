"""
Logique métier avancée de l'espace binôme.

- Tâches : priorité, retard, rappel la veille de l'échéance et répartition
  automatique équitable des tâches « Les deux ».
- Minuteur synchronisé : un seul état partagé par binôme (Pomodoro), lu par
  les deux membres à chaque rafraîchissement de l'espace.
"""

from datetime import timedelta

from django.core.cache import cache
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .models import Notification, PairTask, StudyPair

# ─── Tâches ───────────────────────────────────────────────


def annotate_tasks(tasks, today=None):
    """Ajoute à chaque tâche : overdue, days_late, due_label, due_state."""
    today = today or timezone.localdate()
    for t in tasks:
        t.overdue = False
        t.days_late = 0
        t.due_label = ""
        t.due_state = ""
        if not t.due_date:
            continue
        delta = (t.due_date - today).days
        if t.done:
            t.due_label = t.due_date.strftime("%d/%m")
        elif delta < 0:
            t.overdue = True
            t.days_late = -delta
            t.due_label = f"En retard de {-delta} j" if delta < -1 else "En retard (hier)"
            t.due_state = "late"
        elif delta == 0:
            t.due_label = "Aujourd’hui"
            t.due_state = "today"
        elif delta == 1:
            t.due_label = "Demain"
            t.due_state = "soon"
        else:
            t.due_label = t.due_date.strftime("%d/%m")
    return tasks


def _load(pair, user):
    """Charge de travail actuelle d'un membre (tâches ouvertes pondérées)."""
    return sum(
        t.weight for t in pair.tasks.filter(done=False, assigned_to=user)
    )


def auto_split(pair):
    """Répartit les tâches ouvertes « Les deux » entre les deux membres.

    Algorithme glouton équitable : les tâches sont traitées de la plus urgente
    à la moins urgente (priorité, puis échéance) et chacune est confiée au
    membre dont la charge actuelle (somme des poids : haute 3, normale 2,
    basse 1) est la plus faible. En cas d'égalité, on alterne.
    Retourne {user: [tâches attribuées]}.
    """
    members = pair.members()
    load = {u.pk: _load(pair, u) for u in members}
    result = {u: [] for u in members}
    todo = list(
        pair.tasks.filter(done=False, assigned_to__isnull=True).order_by(
            "priority", models.F("due_date").asc(nulls_last=True), "created_at"
        )
    )
    turn = 0
    for task in todo:
        lowest = min(load.values())
        candidates = [u for u in members if load[u.pk] == lowest]
        user = candidates[turn % len(candidates)] if len(candidates) > 1 else candidates[0]
        turn += 1
        task.assigned_to = user
        task.save(update_fields=["assigned_to"])
        load[user.pk] += task.weight
        result[user].append(task)
    return result


def _name(user):
    return user.get_full_name() or user.username


def send_due_reminders(pairs=None, today=None):
    """Notifie les membres des tâches à rendre demain (ou aujourd'hui).

    Un seul rappel par tâche (champ reminder_sent). Destinataire : la personne
    assignée, ou les deux membres pour une tâche « Les deux ».
    Retourne le nombre de notifications créées.
    """
    today = today or timezone.localdate()
    qs = PairTask.objects.filter(
        done=False,
        reminder_sent=False,
        due_date__gte=today,
        due_date__lte=today + timedelta(days=1),
        pair__status=StudyPair.Status.ACCEPTED,
    ).select_related("pair__inviter", "pair__invitee", "assigned_to")
    if pairs is not None:
        qs = qs.filter(pair__in=pairs)
    sent = 0
    for task in qs:
        when = "aujourd’hui" if task.due_date == today else "demain"
        recipients = [task.assigned_to] if task.assigned_to else task.pair.members()
        prio = " (priorité haute)" if task.priority == PairTask.Priority.HIGH else ""
        for user in recipients:
            Notification.objects.create(
                recipient=user,
                title=f"⏰ Tâche à rendre {when} : {task.title}"[:200],
                message=(
                    f"Rappel de votre espace binôme avec {_name(task.pair.partner_of(user))}{prio}. "
                    f"Échéance le {task.due_date:%d/%m/%Y}."
                ),
                level=Notification.Level.DEADLINE,
                link=reverse("courses:pair_space", args=[task.pair_id]) + "#tasks",
            )
            sent += 1
        task.reminder_sent = True
        task.save(update_fields=["reminder_sent"])
    return sent


REMINDER_CHECK_SECONDS = 600


def maybe_send_reminders_for(user):
    """Vérifie les rappels des binômes de l'utilisateur, au plus toutes les 10 min."""
    key = f"pair-reminders:{user.pk}"
    if cache.get(key):
        return 0
    cache.set(key, True, REMINDER_CHECK_SECONDS)
    pairs = StudyPair.for_user(user).filter(status=StudyPair.Status.ACCEPTED)
    return send_due_reminders(pairs=pairs)


# ─── Minuteur synchronisé ─────────────────────────────────

TIMER_MODES = {25: "focus", 50: "focus", 5: "pause"}


def timer_state(pair, now=None):
    """État partagé du minuteur, au format JSON pour la page.

    status : running | paused | idle | finished
    left   : secondes restantes (calculées côté serveur)
    """
    now = now or timezone.now()
    minutes = pair.timer_minutes or 25
    total = minutes * 60
    if pair.timer_ends_at:
        left = int((pair.timer_ends_at - now).total_seconds())
        status = "running" if left > 0 else "finished"
        left = max(0, left)
    elif pair.timer_left is not None:
        status, left = "paused", int(pair.timer_left)
    else:
        status, left = "idle", total
    return {
        "status": status,
        "minutes": minutes,
        "kind": TIMER_MODES.get(minutes, "focus"),
        "left": left,
        "total": total,
        "by": _name(pair.timer_by) if pair.timer_by_id else "",
        "by_id": pair.timer_by_id,
        "version": pair.timer_updated_at.isoformat() if pair.timer_updated_at else "",
    }


def timer_apply(pair, user, action, minutes=None, now=None):
    """Applique une action (start, pause, reset, mode) au minuteur partagé.

    Retourne True si un focus vient de démarrer (pour prévenir le binôme).
    """
    now = now or timezone.now()
    state = timer_state(pair, now)
    started = False
    if action == "mode" and minutes in TIMER_MODES:
        pair.timer_minutes = minutes
        pair.timer_ends_at = None
        pair.timer_left = None
    elif action == "start":
        if state["status"] != "running":
            left = state["left"] if state["status"] == "paused" else state["total"]
            pair.timer_ends_at = now + timedelta(seconds=left)
            pair.timer_left = None
            started = state["status"] != "paused" and state["kind"] == "focus"
    elif action == "pause":
        if state["status"] == "running":
            pair.timer_left = state["left"]
            pair.timer_ends_at = None
    elif action == "reset":
        pair.timer_ends_at = None
        pair.timer_left = None
    else:
        return False
    pair.timer_by = user
    pair.timer_updated_at = now
    pair.save(update_fields=[
        "timer_minutes", "timer_ends_at", "timer_left", "timer_by", "timer_updated_at",
    ])
    return started
