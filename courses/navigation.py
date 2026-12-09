"""
Navigation UniSphere : sommaires par espace + contexte académique.

Un seul endroit décrit ce que voit chaque rôle (sidebar) et où l'utilisateur
se trouve (barre de contexte : espace › classe › module › section).
Toutes les entrées pointent vers des routes existantes.
"""

from django.urls import NoReverseMatch, reverse

from .programs import PROGRAM_LABELS

SPACES = {
    "student": {"label": "Digital Student Desk", "home": "courses:student_dashboard", "icon": "book"},
    "teacher": {"label": "Academic Studio", "home": "courses:back_dashboard", "icon": "folder"},
    "admin": {"label": "Academic Control Center", "home": "courses:admin_dashboard", "icon": "shield"},
    "preview": {"label": "Aperçu étudiant", "home": "courses:back_course_list", "icon": "eye"},
}


def _item(label, url_name, icon, match, badge=None, query="", perm=None):
    """
    url_name : nom de route de l'app courses, ou « espace:nom » pour une autre app
    (clubs, events, ideas…). query : paramètres ajoutés à l'URL (ex. section=clubs),
    pris en compte pour savoir si l'entrée est active. perm : permission requise.
    """
    return {"label": label, "url_name": url_name, "icon": icon, "match": match,
            "badge": badge, "query": query, "perm": perm}


# ─── Grandes parties de la barre latérale ───────────────────────────────
# Chaque équipe range ses rubriques sous SA partie, repliable : déclarez-la ici
# (libellé + icône), puis donnez sa clé en 3ᵉ élément des sections de NAV.
# Une section sans partie (ex. « Compte ») reste affichée à plat, en bas.
# Entrée « Tableau de bord » commune aux trois espaces, en tête de la barre :
# section sans titre ni partie, affichée à part (vue d'ensemble de toutes les parties).
def _home(url_name):
    return ("", [_item("Tableau de bord", url_name, "dashboard", [url_name])])


GROUPS = {
    "cours": {"label": "Cours et ressources", "icon": "books"},
    "vie": {"label": "Vie étudiante", "icon": "star"},
    "projets": {"label": "Projets d'équipe", "icon": "milestone"},
    "suivi": {"label": "Suivi des étudiants", "icon": "users"},
    "utilisateurs": {"label": "Utilisateurs", "icon": "user"},
    "securite": {"label": "Sécurité", "icon": "shield"},
}


def _collab_section():
    """Espace Collaboration (app collaboration, routes « collaboration:… »)."""
    return ("Projets & tâches", [
        _item("Activité", "collaboration:activity-feed", "history", [
              "collaboration:activity-feed", "collaboration:notification-", "collaboration:message-",
              "collaboration:conversation-", "collaboration:team-performance"]),
        _item("Groupes", "collaboration:group-list", "users", ["collaboration:group-", "collaboration:invitation-"]),
        _item("Projets", "collaboration:project-list", "folder", ["collaboration:project-", "collaboration:shared-file-"]),
        _item("Tâches", "collaboration:task-list", "exercise", ["collaboration:task-"]),
        _item("Réunions", "collaboration:meeting-list", "chat", ["collaboration:meeting-list", "collaboration:meeting-create",
              "collaboration:meeting-detail", "collaboration:meeting-update", "collaboration:meeting-delete",
              "collaboration:meeting-minutes", "collaboration:meeting-decisions", "collaboration:meeting-convert-action",
              "collaboration:meeting-attendance", "collaboration:meeting-cancel", "collaboration:meeting-invite-participant"]),
        _item("Calendrier", "collaboration:meeting-calendar", "calendar", ["collaboration:meeting-calendar"]),
    ], "projets")


NAV = {
    "student": [
        _home("student_dashboard"),
        ("Mon bureau", [
            _item("Mes modules", "front_catalog", "books",
                  ["front_catalog", "front_detail", "front_enroll", "student_series_detail",
                   "student_course_assistant", "student_generate_practice_quiz"]),
            _item("Quiz", "student_quizzes", "quiz", ["student_quizzes", "front_quiz_take", "front_quiz_result"]),
            _item("Messages", "messages_inbox", "chat", ["messages_inbox", "messages_thread", "messages_with_teacher"], badge="messages"),
        ], "cours"),
        ("Mon parcours", [
            _item("Progression", "student_charts", "chart", ["student_charts"]),
            _item("Résultats", "student_results", "result", ["student_results"]),
            _item("Mes enseignants", "student_teachers", "users", ["student_teachers"]),
            _item("Mes collègues", "student_classmates", "user", ["student_classmates"]),
            _item("Certificats", "student_certificates", "certificate",
                  ["student_certificates", "student_certificate_detail"]),
        ], "cours"),
        ("Atelier IA", [
            _item("Tuteur IA", "ai_tutor", "sparkle", ["ai_tutor", "ai_tutor_"]),
            _item("Résumés IA", "ai_summaries", "document", ["ai_summaries", "ai_summary_"]),
        ], "cours"),
        ("Campus", [
            _item("Clubs", "student_dashboard", "star", ["student_dashboard"], query="section=clubs"),
            _item("Événements", "student_dashboard", "calendar", ["student_dashboard"], query="section=events"),
            _item("Idées", "ideas:idea_list", "idea", ["ideas:"]),
        ], "vie"),
        ("Entraide", [
            _item("Binômes d’étude", "student_matching", "pair",
                  ["student_matching", "student_match_contact"], perm="use_matching"),
            _item("Mes binômes", "pair_list", "users", ["pair_"], perm="use_matching"),
            _item("Ma carte étudiant", "student_card", "card", ["student_card", "student_card_qr"], perm="use_matching"),
        ], "vie"),
        _collab_section(),
        ("Compte", [
            _item("Notes", "front_notifications", "bell", ["front_notifications"], badge="unread"),
            _item("Profil", "profile", "user", ["profile", "profile_edit"]),
            _item("Paramètres", "settings", "settings", ["settings"]),
        ]),
    ],
    "teacher": [
        _home("back_dashboard"),
        ("Studio", [
            _item("Modules", "back_course_list", "books",
                  ["back_course_list", "back_course_create", "back_course_detail", "back_course_edit",
                   "back_course_builder", "back_course_analytics", "back_course_submissions",
                   "back_chapter_", "back_series_", "back_submission_grade",
                   "back_resource_create", "back_quiz_create"]),
            _item("Ressources", "back_resource_library", "library",
                  ["back_resource_library", "back_resource_create_standalone", "back_resource_edit"]),
            _item("Centre de quiz", "back_quizzes", "quiz",
                  ["back_quizzes", "back_quiz_create_standalone", "back_quiz_detail", "back_quiz_edit",
                   "back_question_create"]),
            _item("Salle de classe", "back_classroom", "users", ["back_classroom"]),
            _item("Messages", "messages_inbox", "chat", ["messages_inbox", "messages_thread", "messages_with_teacher"], badge="messages"),
        ], "cours"),
        ("Atelier IA", [
            _item("Tuteur IA", "ai_tutor", "sparkle", ["ai_tutor", "ai_tutor_"]),
            _item("Résumés IA", "ai_summaries", "document", ["ai_summaries", "ai_summary_"]),
        ], "cours"),
        ("Mes étudiants", [
            _item("Étudiants", "back_students", "user", ["back_students", "back_student_detail", "back_student_status"]),
            _item("Accompagnement", "back_support", "info", ["back_support"]),
            _item("Recommandations", "back_recommendations", "sparkle", ["back_recommendations"]),
            _item("Présence", "back_attendance", "deadline", ["back_attendance", "back_attendance_"]),
            _item("Annonces", "back_announcements", "announcement", ["back_announcements"]),
            _item("Statistiques", "back_stats", "chart", ["back_stats"]),
        ], "suivi"),
        _collab_section(),
        ("Compte", [
            _item("Notifications", "front_notifications", "bell", ["front_notifications"], badge="unread"),
            _item("Profil", "profile", "user", ["profile", "profile_edit"]),
            _item("Paramètres", "settings", "settings", ["settings"]),
        ]),
    ],
    "admin": [
        _home("admin_dashboard"),
        ("Supervision", [
            _item("Classes", "admin_classes", "folder", ["admin_classes", "admin_class_"]),
            _item("Vestiaire des enseignants", "admin_teacher_lockers", "user", ["admin_teacher_lockers"]),
            _item("Modules", "admin_courses", "books", ["admin_courses", "admin_course_"]),
            _item("Recommandations", "admin_recommendations", "sparkle", ["admin_recommendations"]),
        ], "cours"),
        ("Contenus", [
            _item("Ressources", "admin_resources", "library", ["admin_resources", "admin_resource_"]),
            _item("Quiz", "admin_quizzes", "quiz", ["admin_quizzes", "admin_quiz_", "admin_question_"]),
            _item("Inscriptions", "admin_enrollments", "enroll", ["admin_enrollments", "admin_enrollment_"]),
        ], "cours"),
        ("Plateforme", [
            _item("Départements", "admin_categories", "tag", ["admin_categories"]),
            _item("Diffusion", "admin_notifications", "announcement", ["admin_notifications"]),
        ], "cours"),
        ("Comptes", [
            _item("Utilisateurs", "admin_users", "users", ["admin_users", "admin_user_"]),
            _item("Import en masse", "admin_users_import", "upload", ["admin_users_import"]),
            _item("Groupes / classes", "admin_groups", "folder", ["admin_groups", "admin_group_"]),
            _item("Enseignants", "admin_teachers", "user", ["admin_teachers"]),
            _item("Absences", "admin_absences", "deadline", ["admin_absences"]),
            _item("Comptes inactifs", "admin_inactive_users", "history", ["admin_inactive_users"]),
        ], "utilisateurs"),
        ("Contrôle", [
            _item("Centre de sécurité", "admin_security", "shield", ["admin_security"]),
            _item("Journal d’audit", "admin_audit", "document", ["admin_audit"]),
            _item("Historique des connexions", "admin_login_history", "lock", ["admin_login_history"]),
            _item("Permissions", "admin_permissions", "key", ["admin_permissions"]),
            _item("Données personnelles", "admin_privacy", "eye", ["admin_privacy"]),
        ], "securite"),
        ("Campus", [
            _item("Clubs", "admin_clubs", "star", ["admin_club"]),
            _item("Événements", "admin_events", "calendar", ["admin_event"]),
            _item("Discussions", "admin_discussions", "chat", ["admin_discussion"]),
            _item("Idées", "ideas:admin_idea_list", "idea", ["ideas:"]),
        ], "vie"),
        _collab_section(),
        ("Compte", [
            _item("Profil", "profile", "user", ["profile", "profile_edit"]),
            _item("Paramètres", "settings", "settings", ["settings"]),
        ]),
    ],
}

PREVIEW_NAMES = {"back_course_preview", "back_resource_preview", "back_quiz_preview"}
STUDENT_NAMES = {"front_catalog", "front_detail", "front_enroll", "front_quiz_take", "front_quiz_result"}


def detect_space(url_name, is_admin, is_teacher, is_student):
    if url_name in PREVIEW_NAMES:
        return "preview"
    if url_name.startswith("back_"):
        return "teacher"
    if url_name.startswith("admin_"):
        return "admin"
    if url_name.startswith("student_") or (url_name in STUDENT_NAMES and is_student):
        return "student"
    # Pages partagées (profil, notifications, fiche module vue par un enseignant…)
    if is_admin:
        return "admin"
    if is_teacher:
        return "teacher"
    if is_student:
        return "student"
    return None


def _matches(url_name, patterns):
    return any(url_name == p or (p.endswith(("_", ":", "-")) and url_name.startswith(p)) for p in patterns)


def _query_matches(query, params):
    """Une entrée avec ?section=… n'est active que sur cette section ; sans query, hors sections."""
    wanted = dict(pair.split("=", 1) for pair in query.split("&")) if query else {}
    if wanted:
        return all(params.get(k) == v for k, v in wanted.items())
    return not params.get("section")


def build_nav(space, url_name, unread=0, messages=0, params=None, perms=None):
    counts = {"unread": unread, "messages": messages}
    params = params or {}
    sections = []
    for title, items, *rest in NAV.get(space, []):
        group = rest[0] if rest else None
        built = []
        for it in items:
            if it["perm"] and (perms is None or it["perm"] not in perms):
                continue
            name = it["url_name"] if ":" in it["url_name"] else f"courses:{it['url_name']}"
            try:
                url = reverse(name)
            except NoReverseMatch:
                continue
            if it["query"]:
                url = f"{url}?{it['query']}"
            built.append({
                "label": it["label"],
                "url": url,
                "icon": it["icon"],
                "active": _matches(url_name, it["match"]) and _query_matches(it["query"], params),
                "badge": counts.get(it["badge"]) or None,
            })
        sections.append({"title": title, "items": built, "group": group})
    # Une seule entrée active (la première qui correspond)
    seen = False
    for s in sections:
        for it in s["items"]:
            if it["active"] and seen:
                it["active"] = False
            seen = seen or it["active"]
    return sections


def group_nav(sections):
    """
    Regroupe les sections consécutives d'une même grande partie :
    [{"group": {label, icon, key, active, badge} | None, "sections": [...]}].
    Une partie est ouverte d'office si la page courante s'y trouve.
    """
    blocks = []
    for sec in sections:
        key = sec.get("group")
        if key and blocks and blocks[-1]["group"] and blocks[-1]["group"]["key"] == key:
            blocks[-1]["sections"].append(sec)
            continue
        info = GROUPS.get(key) if key else None
        blocks.append({
            "group": {"key": key, **info} if info else None,
            "sections": [sec],
        })
    for b in blocks:
        if b["group"]:
            items = [it for sec in b["sections"] for it in sec["items"]]
            b["group"]["active"] = any(it["active"] for it in items)
            b["group"]["badge"] = sum(it["badge"] or 0 for it in items) or None
    return blocks


# ─── Barre de contexte : espace › classe › module › section ─────────────

def _crumb(label, url="", level=""):
    return {"label": label, "url": url, "level": level}


def _class_crumb(level_code):
    return _crumb(
        level_code,
        f"{reverse('courses:back_course_list')}?level={level_code}",
        "Classe",
    )


def _teacher_course_crumbs(course):
    return [
        _crumb("Modules", reverse("courses:back_course_list")),
        _class_crumb(course.level),
        _crumb(course.title, reverse("courses:back_course_detail", args=[course.pk]), "Module"),
    ]


_TEACHER_COURSE_SECTIONS = {
    "back_course_edit": "Modifier",
    "back_course_builder": "Éditeur",
    "back_course_analytics": "Statistiques",
    "back_course_submissions": "Rendus",
    "back_resource_create": "Nouvelle ressource",
    "back_quiz_create": "Nouveau quiz",
}


def build_context(request, space, url_name, kwargs):
    """
    Retourne (trail, current, class_code). Ne s'exécute qu'au rendu d'une page
    réussie : la vue a déjà vérifié les droits ; les requêtes restent tout de
    même limitées à l'utilisateur quand c'est pertinent.
    """
    from .models import Certificate, Course, CourseChapter, ExerciseSeries, ExerciseSubmission, Quiz, Resource

    user = request.user
    trail, current, class_code = [], "", ""
    pk = kwargs.get("pk")

    def get(model, **flt):
        return model.objects.filter(**flt).select_related(*_related(model)).first()

    if space == "teacher":
        own = {"instructor": user}
        course = None
        if url_name in ("back_course_detail", *_TEACHER_COURSE_SECTIONS) and (pk or kwargs.get("course_pk")):
            course = get(Course, pk=pk or kwargs.get("course_pk"), **own)
            if course:
                trail = _teacher_course_crumbs(course)
                current = _TEACHER_COURSE_SECTIONS.get(url_name, "")
                if not current:  # fiche du module : le module est la page courante
                    current = trail.pop()["label"]
        elif url_name.startswith("back_chapter_") and pk:
            ch = get(CourseChapter, pk=pk, course__instructor=user)
            if ch:
                course = ch.course
                trail = _teacher_course_crumbs(course)
                if url_name == "back_chapter_edit":
                    trail.append(_crumb(ch.title, reverse("courses:back_chapter_detail", args=[ch.pk]), "Chapitre"))
                    current = "Modifier"
                else:
                    current = ch.title
        elif url_name in ("back_quiz_detail", "back_quiz_edit", "back_question_create"):
            q = get(Quiz, pk=pk or kwargs.get("quiz_pk"), course__instructor=user)
            if q:
                course = q.course
                trail = _teacher_course_crumbs(course)
                if url_name == "back_quiz_detail":
                    current = q.title
                else:
                    trail.append(_crumb(q.title, reverse("courses:back_quiz_detail", args=[q.pk]), "Quiz"))
                    current = "Modifier" if url_name == "back_quiz_edit" else "Nouvelle question"
        elif url_name == "back_resource_edit" and pk:
            r = get(Resource, pk=pk, course__instructor=user)
            if r:
                course = r.course
                trail = _teacher_course_crumbs(course)
                current = f"Ressource · {r.title}"
        elif url_name == "back_series_detail" and pk:
            s = get(ExerciseSeries, pk=pk, course__instructor=user)
            if s:
                course = s.course
                trail = _teacher_course_crumbs(course)
                current = s.title
        elif url_name == "back_submission_grade" and pk:
            sub = get(ExerciseSubmission, pk=pk, series__course__instructor=user)
            if sub:
                course = sub.series.course
                trail = _teacher_course_crumbs(course)
                trail.append(_crumb(sub.series.title, reverse("courses:back_series_detail", args=[sub.series.pk]), "Série"))
                current = "Correction"
        elif url_name in ("back_course_list", "back_course_create"):
            level = (request.GET.get("level") or "").strip()
            if level:
                class_code = level
                if url_name == "back_course_list":
                    trail = [_crumb("Modules", reverse("courses:back_course_list"))]
                    current = PROGRAM_LABELS.get(level, level)
                else:
                    trail = [_crumb("Modules", reverse("courses:back_course_list")), _class_crumb(level)]
                    current = "Nouveau module"
        elif url_name == "back_resource_create_standalone":
            trail, current = [_crumb("Ressources", reverse("courses:back_resource_library"))], "Nouvelle ressource"
        elif url_name == "back_quiz_create_standalone":
            trail, current = [_crumb("Centre de quiz", reverse("courses:back_quizzes"))], "Nouveau quiz"
        if course:
            class_code = course.level

    elif space == "student":
        root = _crumb("Mes modules", reverse("courses:front_catalog"))
        course = None
        if url_name in ("front_detail", "student_course_assistant") and kwargs.get("slug"):
            course = Course.objects.filter(slug=kwargs["slug"], status=Course.Status.PUBLISHED).first()
            if course:
                trail = [root]
                if url_name == "front_detail":
                    current = course.title
                else:
                    trail.append(_crumb(course.title, course.get_absolute_url(), course.code))
                    current = "Assistant"
        elif url_name in ("front_quiz_take", "front_quiz_result"):
            q = get(Quiz, pk=pk or kwargs.get("quiz_pk"), is_published=True)
            if q:
                course = q.course
                trail = [root, _crumb(course.title, course.get_absolute_url(), course.code)]
                if url_name == "front_quiz_take":
                    current = q.title
                else:
                    trail.append(_crumb(q.title, reverse("courses:front_quiz_take", args=[q.pk]), "Quiz"))
                    current = "Résultat"
        elif url_name == "student_series_detail" and pk:
            s = get(ExerciseSeries, pk=pk, is_published=True)
            if s:
                course = s.course
                trail = [root, _crumb(course.title, course.get_absolute_url(), course.code)]
                current = s.title
        elif url_name == "student_certificate_detail" and pk:
            c = get(Certificate, pk=pk, student=user)
            if c:
                trail = [_crumb("Certificats", reverse("courses:student_certificates"))]
                current = c.course.code
        if course:
            class_code = course.level

    elif space == "admin":
        sections = {
            "admin_user_": ("Utilisateurs", "admin_users"),
            "admin_course_": ("Modules", "admin_courses"),
            "admin_resource_": ("Ressources", "admin_resources"),
            "admin_quiz_": ("Quiz", "admin_quizzes"),
            "admin_question_": ("Quiz", "admin_quizzes"),
        }
        labels = {"create": "Nouveau", "edit": "Modifier", "detail": "Fiche"}
        if url_name == "admin_class_detail":
            code = (kwargs or {}).get("code", "")
            trail = [_crumb("Classes", reverse("courses:admin_classes"))]
            current = code
            class_code = code
        for prefix, (label, list_name) in sections.items():
            if url_name.startswith(prefix):
                trail = [_crumb(label, reverse(f"courses:{list_name}"))]
                action = url_name.rsplit("_", 1)[-1]
                current = labels.get(action, "")
                if pk and prefix == "admin_user_":
                    from django.contrib.auth import get_user_model

                    u = get_user_model().objects.filter(pk=pk).first()
                    if u:
                        name = u.get_full_name() or u.username
                        current = name if action == "detail" else f"{current} · {name}"
                break

    elif space == "preview":
        obj_course = None
        if url_name == "back_course_preview" and pk:
            obj_course = get(Course, pk=pk, instructor=user)
        elif url_name == "back_resource_preview" and pk:
            r = get(Resource, pk=pk, course__instructor=user)
            obj_course = r.course if r else None
        elif url_name == "back_quiz_preview" and pk:
            q = get(Quiz, pk=pk, course__instructor=user)
            obj_course = q.course if q else None
        if obj_course:
            trail = _teacher_course_crumbs(obj_course)
            class_code = obj_course.level
        current = "Aperçu étudiant"

    return trail, current, class_code


def _related(model):
    name = model.__name__
    return {
        "CourseChapter": ("course",),
        "Quiz": ("course",),
        "Resource": ("course",),
        "ExerciseSeries": ("course",),
        "ExerciseSubmission": ("series", "series__course"),
        "Certificate": ("course",),
    }.get(name, ())
