"""
Digital Student Desk : la « journée » d'un étudiant, à partir des seules
données enregistrées (échéances, résultats, notes, cursus). Rien n'est inventé :
sans donnée, les fonctions renvoient des listes vides et l'interface affiche
un état vide.
"""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from .models import (
    Certificate,
    ExerciseSeries,
    ExerciseSubmission,
    Notification,
    Quiz,
    QuizAttempt,
)
from .programs import PROGRAM_DEFS, PROGRAM_FILIERE, PROGRAM_LABELS, PROGRAM_YEAR, filiere_label

MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _day_label(dt, now):
    """« aujourd’hui à 10:00 », « demain », « mercredi 9 décembre »."""
    local = timezone.localtime(dt)
    today = timezone.localtime(now).date()
    delta = (local.date() - today).days
    hour = local.strftime("%H:%M")
    if delta == 0:
        return f"aujourd’hui à {hour}"
    if delta == 1:
        return f"demain à {hour}"
    return f"{DAYS[local.weekday()]} {local.day} {MONTHS[local.month - 1]} à {hour}"


def upcoming_work(user, courses, *, horizon_days=45):
    """
    Échéances à venir des modules de l'étudiant, non encore accomplies :
    quiz officiels publiés non réussis, séries publiées non rendues.
    """
    now = timezone.now()
    limit = now + timedelta(days=horizon_days)
    course_ids = [c.pk for c in courses]
    items = []

    quizzes = Quiz.objects.filter(
        course_id__in=course_ids, is_published=True, is_practice=False,
        due_date__gte=now, due_date__lte=limit,
    ).select_related("course")
    passed = set(
        QuizAttempt.objects.filter(student=user, quiz__in=quizzes, passed=True)
        .values_list("quiz_id", flat=True)
    )
    for q in quizzes:
        if q.pk in passed:
            continue
        items.append({
            "kind": "quiz", "kind_label": "Quiz", "title": q.title, "course": q.course,
            "due": q.due_date, "url": reverse("courses:front_quiz_take", args=[q.pk]),
            "cta": "Passer le quiz",
        })

    series = ExerciseSeries.objects.filter(
        course_id__in=course_ids, is_published=True, due_date__gte=now, due_date__lte=limit,
    ).select_related("course")
    done = set(
        ExerciseSubmission.objects.filter(
            student=user, series__in=series,
            status__in=[ExerciseSubmission.Status.SUBMITTED, ExerciseSubmission.Status.GRADED],
        ).values_list("series_id", flat=True)
    )
    for s in series:
        if s.pk in done:
            continue
        items.append({
            "kind": "series", "kind_label": "Série d’exercices", "title": s.title, "course": s.course,
            "due": s.due_date, "url": reverse("courses:student_series_detail", args=[s.pk]),
            "cta": "Ouvrir la série",
        })

    items.sort(key=lambda i: i["due"])
    for i in items:
        hours = (i["due"] - now).total_seconds() / 3600
        i["when"] = _day_label(i["due"], now)
        i["urgency"] = "today" if hours <= 24 else "week" if hours <= 24 * 7 else "later"
    return items


def greeting_now():
    hour = timezone.localtime().hour
    if hour < 12:
        return "Bonjour"
    if hour < 18:
        return "Bon après-midi"
    return "Bonsoir"


def day_subtitle(work, unread, passed_this_week):
    """Une phrase, choisie par priorité (cf. composant Academic Day)."""
    if work and work[0]["urgency"] == "today":
        w = work[0]
        return {"lead": f"{w['kind_label']} « {w['title']} »", "rest": f" est à rendre {w['when']}."}
    if work and work[0]["urgency"] == "week":
        w = work[0]
        others = len([x for x in work if x["urgency"] in ("today", "week")]) - 1
        tail = f" {others} autre{'s' if others > 1 else ''} échéance{'s' if others > 1 else ''} cette semaine." if others > 0 else ""
        return {"lead": f"{w['kind_label']} « {w['title']} »", "rest": f" est à rendre {w['when']}.{tail}"}
    if unread:
        return {"lead": f"{unread} nouvelle{'s' if unread > 1 else ''} note{'s' if unread > 1 else ''}",
                "rest": " vous attend" + ("ent" if unread > 1 else "") + " dans vos notes."}
    if passed_this_week:
        return {"lead": f"{passed_this_week} évaluation{'s' if passed_this_week > 1 else ''} réussie{'s' if passed_this_week > 1 else ''}",
                "rest": " cette semaine."}
    return {"lead": "", "rest": "Rien d’urgent aujourd’hui. Vos modules sont prêts quand vous l’êtes."}


def curriculum_path(level_code):
    """
    Position de l'étudiant dans le cursus réel de sa filière (programs.py).
    Les années précédentes sont « passées » sans prétendre à un résultat
    (UniSphere n'a pas l'historique) ; l'année courante est « ici ».
    """
    if not level_code or level_code not in PROGRAM_FILIERE:
        return None
    filiere = PROGRAM_FILIERE[level_code]
    current_year = PROGRAM_YEAR[level_code]
    specialty = level_code.split("-", 1)[1] if "-" in level_code else ""

    def tail(code):  # « 4A — Fintech » → « Fintech »
        label = PROGRAM_LABELS.get(code, code)
        return label.split("—", 1)[-1].strip() if "—" in label else label

    by_year = {}
    for code, _label, fil, year in PROGRAM_DEFS:
        if fil == filiere:
            by_year.setdefault(year, []).append(code)

    steps = []
    for year in sorted(by_year):
        codes = by_year[year]
        if year == current_year:
            title, detail, state = level_code, tail(level_code), "here"
        elif year > current_year and specialty and any(c.endswith("-" + specialty) for c in codes):
            # étudiant déjà spécialisé : on montre la suite de sa spécialité
            code = next(c for c in codes if c.endswith("-" + specialty))
            title, detail, state = code, tail(code), "next"
        else:
            prefixes = sorted({c.split("-", 1)[0] for c in codes})
            title = " · ".join(prefixes)
            detail = " · ".join(dict.fromkeys(tail(c) for c in codes))
            state = "past" if year < current_year else "next"
        steps.append({"year": year, "title": title, "detail": detail, "state": state})
    return {"filiere": filiere_label(level_code), "steps": steps}


def milestones(user, course_cards):
    """Jalons réellement obtenus, et uniquement ceux-là."""
    items = []
    for cert in Certificate.objects.filter(student=user).select_related("course").order_by("issued_at"):
        items.append({"done": True, "label": f"Certificat obtenu — {cert.course.title}",
                      "when": cert.issued_at,
                      "url": reverse("courses:student_certificate_detail", args=[cert.pk])})
    finished = [c for c in course_cards if c["progress"]["measurable"] and c["progress"]["percent"] >= 100]
    if finished:
        items.append({"done": True, "label": f"{len(finished)} module{'s' if len(finished) > 1 else ''} évalué{'s' if len(finished) > 1 else ''} terminé{'s' if len(finished) > 1 else ''}",
                      "when": None, "url": ""})
    graded = ExerciseSubmission.objects.filter(student=user, status=ExerciseSubmission.Status.GRADED).count()
    if graded:
        items.append({"done": True, "label": f"{graded} série{'s' if graded > 1 else ''} d’exercices corrigée{'s' if graded > 1 else ''}",
                      "when": None, "url": ""})
    return items


def agenda(work):
    """Échéances groupées par mois (vue calendrier en liste)."""
    months = []
    for item in work:
        local = timezone.localtime(item["due"])
        key = (local.year, local.month)
        if not months or months[-1]["key"] != key:
            months.append({"key": key, "label": f"{MONTHS[local.month - 1].capitalize()} {local.year}", "events": []})
        months[-1]["events"].append({
            **item,
            "day": local.day,
            "weekday": DAYS[local.weekday()][:3] + ".",
            "time": local.strftime("%H:%M"),
        })
    return months


def unread_notes(user, limit=3):
    return list(Notification.objects.filter(recipient=user, is_read=False).order_by("-created_at")[:limit])


def passed_this_week(user):
    return QuizAttempt.objects.filter(
        student=user, passed=True, completed_at__gte=timezone.now() - timedelta(days=7)
    ).values("quiz").distinct().count()
