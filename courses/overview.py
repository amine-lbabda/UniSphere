"""
Vue d'ensemble commune, en haut des trois tableaux de bord.

Une seule bande rassemble ce que chaque partie du projet sait de l'utilisateur
(cours et ressources, gestion des utilisateurs, clubs, événements, idées),
avec uniquement des chiffres réels : rien n'est estimé ni inventé. Chaque
tuile renvoie vers la page qui permet d'agir.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.urls import NoReverseMatch, reverse
from django.utils import timezone


def _url(name, *args, query=""):
    try:
        url = reverse(name, args=args)
    except NoReverseMatch:
        return ""
    return f"{url}?{query}" if query else url


def _tile(label, value, *, icon, url="", hint="", meter=None, tone="", suffix=""):
    """meter : 0–100 pour une jauge ; tone : '', 'warn', 'ok', 'alert'."""
    return {
        "label": label, "value": value, "icon": icon, "url": url, "hint": hint,
        "meter": None if meter is None else max(0, min(100, round(meter))),
        "tone": tone, "suffix": suffix, "numeric": isinstance(value, int),
    }


def _part(key, label, icon, tiles):
    return {"key": key, "label": label, "icon": icon, "tiles": [t for t in tiles if t]}


def _profile_completion(profile, fields):
    filled = sum(1 for f in fields if getattr(profile, f, None))
    return round(100 * filled / len(fields)) if fields else 0


def _campus_events_upcoming():
    from EventsApp.models import Evenements

    return Evenements.objects.filter(end_date__gte=timezone.localdate())


# ─── Projets d'équipe (espace Collaboration) ───────────────


def _team(user, space):
    from collaboration.summary import team_snapshot

    t = team_snapshot(user, space)
    student = space == "student"
    # Hors étudiant, les listes « mes projets / mes tâches » sont celles de l’utilisateur
    # (vides) : on renvoie vers les groupes de ses classes.
    browse = _url("collaboration:group-discover")
    nxt = t["next_meeting"]
    meeting_hint = f"{nxt.title} · {nxt.date:%d/%m} {nxt.start_time:%H:%M}" if nxt else "aucune de prévue"
    tiles = [
        _tile("Groupes" if space != "student" else "Mes groupes", t["group_count"], icon="users",
              url=_url("collaboration:group-list" if space == "student" else "collaboration:group-discover"),
              hint=f"{t['invitations']} invitation{'s' if t['invitations'] != 1 else ''} en attente"
              if t["invitations"] else ""),
        _tile("Projets actifs", t["active_count"], icon="folder", url=_url("collaboration:project-list") if student else browse,
              meter=t["avg_progress"], hint=f"avancement moyen {t['avg_progress']} %"
              if t["avg_progress"] is not None else f"sur {t['project_count']} projet{'s' if t['project_count'] != 1 else ''}"),
        _tile("Mes tâches ouvertes" if space == "student" else "Tâches ouvertes", t["open_task_count"],
              icon="exercise", url=_url("collaboration:task-list") if student else browse,
              tone="alert" if t["overdue_count"] else ("ok" if not t["open_task_count"] else ""),
              hint=f"{t['overdue_count']} en retard" if t["overdue_count"] else "aucune en retard"),
        _tile("Réunions 7 jours", t["meeting_count_week"], icon="calendar",
              url=_url("collaboration:meeting-calendar") if student else browse, hint=meeting_hint),
    ]
    return _part("projets", "Projets d’équipe", "milestone", tiles)


# ─── Étudiant ──────────────────────────────────────────────


def _student(user):
    from . import student_desk as desk
    from .messaging import unread_message_count
    from .models import Certificate, Course, Notification, StudyPair, UserProfile
    from .permissions import user_permissions
    from .views import _module_progress

    profile = UserProfile.objects.filter(user=user).first()
    level = getattr(profile, "academic_level", "")
    courses = list(
        Course.objects.filter(
            enrollments__student=user, status=Course.Status.PUBLISHED, is_visible=True, level=level
        ).prefetch_related("quizzes")
    )
    progress = [_module_progress(user, c, list(c.quizzes.all())) for c in courses]
    measured = [p["percent"] for p in progress if p["measurable"]]
    avg = round(sum(measured) / len(measured)) if measured else None
    soon = [w for w in desk.upcoming_work(user, courses, horizon_days=7)]
    certs = Certificate.objects.filter(student=user).count()

    cours = _part("cours", "Cours et ressources", "books", [
        _tile("Modules suivis", len(courses), icon="book", url=_url("courses:front_catalog"),
              hint=f"classe {level}" if level else ""),
        _tile("Progression", avg if avg is not None else "—", icon="chart", suffix="%" if avg is not None else "",
              url=_url("courses:student_charts"), meter=avg,
              hint=f"sur {len(measured)} module{'s' if len(measured) != 1 else ''} mesurable{'s' if len(measured) != 1 else ''}"
              if measured else "rien à mesurer encore"),
        _tile("Échéances 7 jours", len(soon), icon="deadline", url=_url("courses:student_quizzes"),
              tone="warn" if soon else "ok", hint=soon[0]["title"] if soon else "rien d’urgent"),
        _tile("Certificats", certs, icon="certificate", url=_url("courses:student_certificates")),
        _tile("Messages non lus", unread_message_count(user), icon="chat", url=_url("courses:messages_inbox")),
    ])

    from ClubsApp.models import ClubMembership
    from IdeasApp.models import Idea

    clubs = ClubMembership.objects.filter(member=user).count()
    events = _campus_events_upcoming().filter(participants=user).count()
    ideas = Idea.objects.filter(author=user)
    pending_ideas = ideas.filter(status="pending").count()
    tiles_vie = [
        _tile("Mes clubs", clubs, icon="star", url=_url("courses:student_dashboard", query="section=clubs")),
        _tile("Mes événements", events, icon="calendar", url=_url("courses:student_dashboard", query="section=events"),
              hint="à venir, inscrit(e)"),
        _tile("Mes idées", ideas.count(), icon="idea", url=_url("ideas:idea_list"),
              hint=f"{pending_ideas} en attente" if pending_ideas else ""),
    ]
    if "use_matching" in user_permissions(user):
        pairs = StudyPair.objects.filter(Q(inviter=user) | Q(invitee=user), status=StudyPair.Status.ACCEPTED).count()
        tiles_vie.append(_tile("Binômes actifs", pairs, icon="pair", url=_url("courses:pair_list")))
    vie = _part("vie", "Vie étudiante", "star", tiles_vie)

    done = _profile_completion(profile, ["photo", "phone", "skills", "interests", "bio", "student_id"]) if profile else 0
    compte = _part("compte", "Mon compte", "user", [
        _tile("Profil complété", done, icon="user", suffix="%", meter=done, url=_url("courses:profile_edit"),
              tone="ok" if done == 100 else "warn"),
        _tile("Notes non lues", Notification.objects.filter(recipient=user, is_read=False).count(),
              icon="bell", url=_url("courses:front_notifications")),
    ])
    return [cours, _team(user, "student"), vie, compte]


# ─── Enseignant ────────────────────────────────────────────


def _teacher(user):
    from .intelligence import students_needing_support
    from .messaging import unread_message_count
    from .models import (
        Announcement,
        AttendanceSession,
        Course,
        ExerciseSubmission,
        Notification,
        UserProfile,
        teacher_assigned_program_codes,
    )
    from .teacher_views import my_students

    mine = Course.objects.filter(instructor=user)
    total = mine.count()
    published = sum(1 for c in mine if c.is_student_accessible)
    to_grade = ExerciseSubmission.objects.filter(
        series__course__instructor=user, status=ExerciseSubmission.Status.SUBMITTED
    ).count()
    classes = teacher_assigned_program_codes(user)
    cours = _part("cours", "Cours et ressources", "books", [
        _tile("Modules publiés", published, icon="books", url=_url("courses:back_course_list"),
              meter=100 * published / total if total else None, hint=f"sur {total} module{'s' if total != 1 else ''}"),
        _tile("Classes affectées", len(classes), icon="folder", url=_url("courses:back_classroom"),
              hint=", ".join(classes[:4]) + ("…" if len(classes) > 4 else "")),
        _tile("Rendus à corriger", to_grade, icon="exercise", url=_url("courses:back_dashboard"),
              tone="warn" if to_grade else "ok"),
        _tile("Messages non lus", unread_message_count(user), icon="chat", url=_url("courses:messages_inbox")),
    ])

    students = my_students(user)
    at_risk = len(students_needing_support(students))
    month = timezone.now() - timedelta(days=30)
    suivi = _part("suivi", "Suivi des étudiants", "users", [
        _tile("Mes étudiants", students.count(), icon="users", url=_url("courses:back_students")),
        _tile("À accompagner", at_risk, icon="info", url=_url("courses:back_support"),
              tone="alert" if at_risk else "ok"),
        _tile("Séances ouvertes", AttendanceSession.objects.filter(teacher=user, closed_at__isnull=True).count(),
              icon="deadline", url=_url("courses:back_attendance")),
        _tile("Annonces (30 j)", Announcement.objects.filter(sender=user, created_at__gte=month).count(),
              icon="announcement", url=_url("courses:back_announcements")),
    ])

    profile = UserProfile.objects.filter(user=user).first()
    done = _profile_completion(profile, ["photo", "phone", "department", "grade", "specialties", "office", "office_hours", "bio"]) if profile else 0
    compte = _part("compte", "Campus et compte", "user", [
        _tile("Événements à venir", _campus_events_upcoming().count(), icon="calendar", url=_url("events:liste")),
        _tile("Profil professionnel", done, icon="user", suffix="%", meter=done, url=_url("courses:profile_edit"),
              tone="ok" if done == 100 else "warn", hint="visible par vos étudiants"),
        _tile("Notifications", Notification.objects.filter(recipient=user, is_read=False).count(),
              icon="bell", url=_url("courses:front_notifications")),
    ])
    return [cours, suivi, _team(user, "teacher"), compte]


# ─── Admin ─────────────────────────────────────────────────


def _admin(user):
    from ClubsApp.models import Clubs
    from IdeasApp.models import Idea

    from .intelligence import inactive_accounts
    from .models import (
        AccountLock,
        Course,
        ExerciseSubmission,
        LoginHistory,
        TeacherProgramAssignment,
        UserProfile,
    )
    from .sync import sync_report

    User = get_user_model()
    now = timezone.now()
    roles = UserProfile.objects.values_list("role", flat=True)
    n_students = sum(1 for r in roles if r == UserProfile.Role.STUDENT)
    n_teachers = sum(1 for r in roles if r == UserProfile.Role.TEACHER)
    pending = User.objects.filter(password__startswith="!", last_login__isnull=True).count()
    locked = AccountLock.objects.filter(locked_until__gt=now).count()
    failed = LoginHistory.objects.filter(
        event=LoginHistory.Event.FAILED, created_at__gte=now - timedelta(days=1)).count()
    users = _part("utilisateurs", "Utilisateurs et sécurité", "shield", [
        _tile("Comptes", User.objects.count(), icon="users", url=_url("courses:admin_users"),
              hint=f"{n_students} étudiants · {n_teachers} enseignants"),
        _tile("Invitations en attente", pending, icon="send", url=_url("courses:admin_users"),
              tone="warn" if pending else "ok"),
        _tile("Inactifs 30 j", len(inactive_accounts(days=30)), icon="history",
              url=_url("courses:admin_inactive_users")),
        _tile("Connexions aujourd’hui", LoginHistory.objects.filter(
            event=LoginHistory.Event.LOGIN, created_at__date=timezone.localdate()).count(),
            icon="lock", url=_url("courses:admin_login_history")),
        _tile("Échecs 24 h", failed, icon="key", url=_url("courses:admin_login_history", query="event=failed"),
              tone="alert" if locked else ("warn" if failed else "ok"),
              hint=f"{locked} compte{'s' if locked != 1 else ''} verrouillé{'s' if locked != 1 else ''}" if locked else ""),
    ])

    from .programs import PROGRAM_LABELS

    total = Course.objects.count()
    published = Course.objects.filter(status=Course.Status.PUBLISHED, is_visible=True).count()
    classes_with_students = set(UserProfile.objects.filter(role=UserProfile.Role.STUDENT)
                                .values_list("academic_level", flat=True)) & set(PROGRAM_LABELS)
    covered = set(TeacherProgramAssignment.objects.values_list("program_code", flat=True))
    orphan = sorted(classes_with_students - covered)
    gaps = sum(len(e["items"]) for e in sync_report())
    cours = _part("cours", "Cours et ressources", "books", [
        _tile("Modules visibles", published, icon="books", url=_url("courses:admin_courses"),
              meter=100 * published / total if total else None, hint=f"sur {total}"),
        _tile("Classes sans enseignant", len(orphan), icon="folder", url=_url("courses:admin_classes"),
              tone="alert" if orphan else "ok", hint=", ".join(orphan[:4])),
        _tile("Rendus en attente", ExerciseSubmission.objects.filter(
            status=ExerciseSubmission.Status.SUBMITTED).count(), icon="exercise"),
        _tile("Synchro comptes ↔ cours", gaps if gaps else "OK", icon="shield",
              tone="alert" if gaps else "ok",
              hint="écart(s) : python manage.py check_sync" if gaps else "classes et inscriptions alignées"),
    ])

    vie = _part("vie", "Vie étudiante", "star", [
        _tile("Clubs à valider", Clubs.objects.filter(status="pending").count(), icon="star",
              url=_url("courses:admin_clubs")),
        _tile("Événements à venir", _campus_events_upcoming().count(), icon="calendar",
              url=_url("courses:admin_events")),
        _tile("Idées en attente", Idea.objects.filter(status="pending").count(), icon="idea",
              url=_url("ideas:admin_idea_list")),
    ])
    return [users, cours, _team(user, "admin"), vie]


BUILDERS = {"student": _student, "teacher": _teacher, "admin": _admin}
TITLES = {
    "student": "Votre semaine, en un coup d’œil",
    "teacher": "Votre studio, en un coup d’œil",
    "admin": "Le campus, en un coup d’œil",
}


def build_overview(user, space):
    builder = BUILDERS.get(space)
    if not builder or not user.is_authenticated:
        return None
    return {"space": space, "title": TITLES[space], "today": timezone.localdate(), "parts": builder(user)}
