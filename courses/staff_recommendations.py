"""
Recommandations par étudiant — vue enseignant / administrateur.

Réutilise exactement le moteur du tableau de bord étudiant
(`recommendations.personal_recommendations`) pour chaque étudiant d'une classe,
en lecture seule : aucune affectation de module, aucun certificat délivré,
aucune notification. Un enseignant ne voit que les classes qui lui sont
affectées ; l'administrateur les voit toutes.
"""
from django.contrib.auth import get_user_model

from .models import Course, UserProfile
from .programs import PROGRAM_CHOICES, PROGRAM_LABELS

# Ce que l'enseignant doit voir d'abord : les signaux d'alerte.
ALERT_KINDS = {"retry", "prereq"}

FILTERS = [
    ("", "Tous"),
    ("alert", "À accompagner"),
    ("finish", "Proches du certificat"),
    ("idle", "Sans activité"),
]


def visible_classes(viewer):
    """[(code, libellé)] des classes que le compte peut consulter, dans l'ordre du cursus."""
    from collaboration.levels import visible_levels

    allowed = visible_levels(viewer)
    return [(code, label) for code, label in PROGRAM_CHOICES if allowed is None or code in allowed]


def _initials(user):
    first, last = (user.first_name or "").strip(), (user.last_name or "").strip()
    if first or last:
        return ((first[:1] or "") + (last[:1] or "")).upper()
    return (user.username or "?")[:2].upper()


def student_row(student, level, limit=4):
    """Les recommandations d'un étudiant, telles qu'il les voit sur son bureau."""
    from .recommendations import personal_recommendations
    from .views import _module_progress

    courses = (
        Course.objects.filter(
            enrollments__student=student,
            status=Course.Status.PUBLISHED,
            is_visible=True,
            level=level,
        )
        .select_related("category")
        .prefetch_related("quizzes")
        .order_by("code")
    )
    cards = [{"course": c, "progress": _module_progress(student, c, list(c.quizzes.all()))} for c in courses]
    recs, learner = personal_recommendations(student, cards, limit=limit)

    measurable = [c["progress"] for c in cards if c["progress"]["measurable"]]
    average = round(sum(p["percent"] for p in measurable) / len(measurable)) if measurable else None
    started = any(p["items_done"] for p in measurable)
    kinds = {r["kind"] for r in recs}
    return {
        "user": student,
        "initials": _initials(student),
        "recommendations": recs,
        "learner": learner,
        "module_count": len(cards),
        "average": average,
        "alert": bool(kinds & ALERT_KINDS),
        "finish": "finish" in kinds,
        "idle": bool(measurable) and not started,
    }


def class_recommendations(level, flt=""):
    """Lignes de la classe (filtrées) et synthèse calculée sur toute la classe."""
    User = get_user_model()
    students = (
        User.objects.filter(
            is_active=True,
            profile__role=UserProfile.Role.STUDENT,
            profile__academic_level=level,
        )
        .select_related("profile")
        .order_by("last_name", "first_name", "username")
    )
    rows = [student_row(s, level) for s in students]
    summary = {
        "students": len(rows),
        "alert": sum(r["alert"] for r in rows),
        "finish": sum(r["finish"] for r in rows),
        "idle": sum(r["idle"] for r in rows),
        "label": PROGRAM_LABELS.get(level, level),
    }
    if flt in {"alert", "finish", "idle"}:
        rows = [r for r in rows if r[flt]]
    # Les étudiants à accompagner en tête, puis l'ordre alphabétique.
    rows.sort(key=lambda r: not r["alert"])
    return rows, summary
