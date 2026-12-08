"""
Moteur « intelligent » de la gestion des utilisateurs (règles explicables,
sans dépendance externe) :

- analyse du comportement d'apprentissage ;
- détection des étudiants nécessitant un accompagnement ;
- recommandation personnalisée de cours / activités ;
- matching intelligent entre étudiants ;
- détection des comptes inactifs.
"""

from collections import defaultdict
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Max, Q
from django.utils import timezone

from .models import (
    Course,
    Enrollment,
    LoginHistory,
    Quiz,
    QuizAttempt,
    Resource,
    UserActivity,
    UserProfile,
)
from .programs import PROGRAM_FILIERE


# ─── Outils ────────────────────────────────────────────────


def _best_scores_by_quiz(user):
    """{quiz_id: meilleur score} pour un étudiant."""
    best = {}
    for quiz_id, score in QuizAttempt.objects.filter(student=user).values_list(
        "quiz_id", "score"
    ):
        if score > best.get(quiz_id, -1):
            best[quiz_id] = score
    return best


def course_scores(user):
    """{course_id: moyenne des meilleurs scores aux quiz du module}."""
    best = _best_scores_by_quiz(user)
    if not best:
        return {}
    per_course = defaultdict(list)
    for quiz_id, course_id in Quiz.objects.filter(pk__in=best).values_list(
        "pk", "course_id"
    ):
        per_course[course_id].append(best[quiz_id])
    return {cid: sum(v) / len(v) for cid, v in per_course.items()}


def last_seen(user):
    """Dernière trace d'activité connue (connexion, page, quiz)."""
    candidates = [user.last_login]
    candidates.append(
        UserActivity.objects.filter(user=user).aggregate(m=Max("created_at"))["m"]
    )
    candidates.append(
        QuizAttempt.objects.filter(student=user).aggregate(m=Max("completed_at"))["m"]
    )
    candidates = [c for c in candidates if c]
    return max(candidates) if candidates else None


def _tags(profile):
    return {t.lower() for t in profile.skill_list + profile.interest_list}


# ─── Comportement d'apprentissage ─────────────────────────


TIME_SLOTS = (
    (5, 12, "le matin"),
    (12, 18, "l’après-midi"),
    (18, 23, "le soir"),
)


def _slot(hour):
    for start, end, label in TIME_SLOTS:
        if start <= hour < end:
            return label
    return "la nuit"


def learning_behavior(user):
    now = timezone.now()
    attempts = list(
        QuizAttempt.objects.filter(student=user).order_by("completed_at")
    )
    scores = [a.score for a in attempts]
    total = len(attempts)
    avg = round(sum(scores) / total, 1) if total else None
    pass_rate = round(100 * sum(a.passed for a in attempts) / total) if total else None

    trend = None
    if total >= 4:
        k = min(3, total // 2)
        recent = sum(scores[-k:]) / k
        before = sum(scores[-2 * k : -k]) / k
        trend = round(recent - before, 1)

    distinct_quizzes = len({a.quiz_id for a in attempts})
    retries = round(total / distinct_quizzes, 2) if distinct_quizzes else 0

    since = now - timedelta(days=30)
    activity_qs = UserActivity.objects.filter(user=user, created_at__gte=since)
    stamps = list(activity_qs.values_list("created_at", flat=True))
    stamps += [a.completed_at for a in attempts if a.completed_at >= since]
    stamps += list(
        LoginHistory.objects.filter(
            user=user, event=LoginHistory.Event.LOGIN, created_at__gte=since
        ).values_list("created_at", flat=True)
    )
    active_days = len({timezone.localtime(s).date() for s in stamps})

    hours = defaultdict(int)
    for s in stamps:
        hours[_slot(timezone.localtime(s).hour)] += 1
    preferred_slot = max(hours, key=hours.get) if hours else None

    seen = last_seen(user)
    days_since = (now - seen).days if seen else None

    # Activité hebdomadaire (8 dernières semaines) pour le graphique.
    week_labels, week_attempts, week_views = [], [], []
    for i in range(7, -1, -1):
        start = now - timedelta(days=7 * (i + 1))
        end = now - timedelta(days=7 * i)
        week_labels.append(timezone.localtime(end).strftime("%d/%m"))
        week_attempts.append(sum(1 for a in attempts if start <= a.completed_at < end))
        week_views.append(
            UserActivity.objects.filter(
                user=user, created_at__gte=start, created_at__lt=end
            ).count()
        )

    # Profil d'apprenant
    if total == 0 and active_days == 0:
        learner_type = ("Nouveau / pas encore actif", "neutral")
    elif days_since is not None and days_since > 14:
        learner_type = ("Décrochage possible", "danger")
    elif avg is not None and avg >= 75 and active_days >= 4:
        learner_type = ("Régulier et performant", "success")
    elif trend is not None and trend >= 10:
        learner_type = ("En nette progression", "success")
    elif avg is not None and avg < 50:
        learner_type = ("En difficulté", "danger")
    elif retries >= 2:
        learner_type = ("Persévérant (retente les quiz)", "info")
    elif active_days >= 8:
        learner_type = ("Assidu", "info")
    else:
        learner_type = ("Apprentissage occasionnel", "warn")

    insights = []
    if preferred_slot:
        insights.append(f"Étudie surtout {preferred_slot}.")
    if active_days:
        insights.append(f"Actif {active_days} jour(s) sur les 30 derniers.")
    if trend is not None:
        if trend > 0:
            insights.append(f"Scores en hausse de {trend} points sur les derniers quiz.")
        elif trend < 0:
            insights.append(f"Scores en baisse de {abs(trend)} points sur les derniers quiz.")
        else:
            insights.append("Scores stables.")
    if retries >= 1.5:
        insights.append(f"Retente en moyenne {retries} fois chaque quiz.")
    if days_since is not None and days_since > 7:
        insights.append(f"Aucune activité depuis {days_since} jours.")

    return {
        "attempts": total,
        "avg_score": avg,
        "pass_rate": pass_rate,
        "trend": trend,
        "retries": retries,
        "active_days": active_days,
        "preferred_slot": preferred_slot,
        "last_seen": seen,
        "days_since": days_since,
        "learner_type": learner_type[0],
        "learner_tone": learner_type[1],
        "insights": insights,
        "chart": {
            "labels": week_labels,
            "attempts": week_attempts,
            "views": week_views,
        },
    }


# ─── Accompagnement ───────────────────────────────────────


def support_assessment(user, behavior=None):
    """Score de risque 0–100 + raisons + actions conseillées."""
    behavior = behavior or learning_behavior(user)
    score = 0
    reasons, actions = [], []
    now = timezone.now()

    ds = behavior["days_since"]
    if ds is None:
        if (now - user.date_joined).days > 7:
            score += 25
            reasons.append("Aucune activité depuis l’inscription")
            actions.append("Contacter l’étudiant pour vérifier son accès à la plateforme")
    elif ds > 21:
        score += 30
        reasons.append(f"Inactif depuis {ds} jours")
        actions.append("Envoyer un message de relance")
    elif ds > 10:
        score += 15
        reasons.append(f"Peu actif ({ds} jours sans activité)")

    avg = behavior["avg_score"]
    if avg is not None:
        if avg < 50:
            score += 30
            reasons.append(f"Moyenne faible aux quiz ({avg}%)")
            actions.append("Proposer une séance de soutien / tutorat")
        elif avg < 60:
            score += 15
            reasons.append(f"Moyenne fragile ({avg}%)")

    if behavior["attempts"] >= 2 and (behavior["pass_rate"] or 0) < 50:
        score += 20
        reasons.append(f"Taux de réussite bas ({behavior['pass_rate']}%)")
        actions.append("Recommander des ressources de révision ciblées")

    if behavior["trend"] is not None and behavior["trend"] <= -10:
        score += 15
        reasons.append(f"Résultats en baisse ({behavior['trend']} pts)")
        actions.append("Entretien de suivi pédagogique")

    pending = (
        Quiz.objects.filter(
            is_published=True, course__enrollments__student=user
        )
        .exclude(attempts__student=user)
        .distinct()
        .count()
    )
    if pending >= 3:
        score += 10
        reasons.append(f"{pending} quiz publiés non tentés")
        actions.append("Rappeler les échéances des quiz")

    score = min(100, score)
    if score >= 60:
        level, tone = "Élevé", "danger"
    elif score >= 30:
        level, tone = "Modéré", "warn"
    else:
        level, tone = "Faible", "success"
    if not actions and score < 30:
        actions.append("Aucune action nécessaire — continuer le suivi normal")
    return {
        "score": score,
        "level": level,
        "tone": tone,
        "reasons": reasons,
        "actions": list(dict.fromkeys(actions)),
        "pending_quizzes": pending,
        "needs_support": score >= 30,
    }


def students_needing_support(queryset=None, min_score=30):
    """Liste triée des étudiants avec score de risque ≥ min_score."""
    User = get_user_model()
    qs = queryset if queryset is not None else User.objects.filter(
        profile__role=UserProfile.Role.STUDENT, is_active=True
    )
    from .models import UserPreferences

    absent = UserPreferences.absent_user_ids()  # en stage / malade : pas d'alerte
    rows = []
    for u in qs.exclude(pk__in=absent).select_related("profile"):
        behavior = learning_behavior(u)
        assessment = support_assessment(u, behavior)
        if assessment["score"] >= min_score:
            rows.append({"user": u, "behavior": behavior, "support": assessment})
    rows.sort(key=lambda r: -r["support"]["score"])
    return rows


# ─── Matching entre étudiants ─────────────────────────────


def match_students(user, limit=8, same_program=False):
    """
    Score de compatibilité 0–100 entre l'étudiant et ses pairs :
    - compétences / intérêts communs (35) ;
    - complémentarité : l'un est fort là où l'autre est faible (35) ;
    - niveau global proche (15) ;
    - même parcours (15) ou même filière (8) ;
    - même classe cette année (+5).
    same_program=True : uniquement les étudiants du même parcours (ex. 3IA).
    limit=None : tous les résultats.
    """
    me = UserProfile.objects.filter(user=user).first()
    if not me or not me.is_student:
        return []
    my_tags = _tags(me)
    my_scores = course_scores(user)
    my_avg = sum(my_scores.values()) / len(my_scores) if my_scores else None
    my_filiere = PROGRAM_FILIERE.get(me.academic_level)
    same_filiere_levels = [
        code for code, fil in PROGRAM_FILIERE.items() if fil == my_filiere
    ]

    peers = UserProfile.objects.filter(
        role=UserProfile.Role.STUDENT,
        user__is_active=True,
        academic_level__in=[me.academic_level] if same_program else (same_filiere_levels or [me.academic_level]),
    ).exclude(user=user).exclude(
        user__preferences__matching_visible=False  # a choisi d'être invisible
    ).select_related("user")

    from .models import UserPreferences

    peers = peers.exclude(user_id__in=UserPreferences.absent_user_ids())  # mode absence

    avail = dict(
        UserPreferences.objects.filter(
            user__in=[user] + [p.user_id for p in peers]
        ).values_list("user_id", "availability")
    )
    my_slots = set(avail.get(user.pk) or [])

    course_names = dict(Course.objects.values_list("pk", "title"))
    from .classes import class_map

    classes = class_map([user.pk] + [p.user_id for p in peers])
    my_class = classes.get(user.pk)
    results = []
    for p in peers:
        reasons = []
        score = 0.0
        tags = _tags(p)
        common = my_tags & tags
        union = my_tags | tags
        if union:
            score += 35 * len(common) / len(union)
        if common:
            reasons.append("Intérêts / compétences communs : " + ", ".join(sorted(common)))

        their = course_scores(p.user)
        helps_me, i_help = [], []
        for cid in set(my_scores) & set(their):
            if their[cid] >= 70 and my_scores[cid] < 60:
                helps_me.append(course_names.get(cid, "?"))
            elif my_scores[cid] >= 70 and their[cid] < 60:
                i_help.append(course_names.get(cid, "?"))
        comp = min(1.0, (len(helps_me) + len(i_help)) / 2)
        score += 35 * comp
        if helps_me:
            reasons.append("Peut vous aider en " + ", ".join(helps_me))
        if i_help:
            reasons.append("Vous pouvez l’aider en " + ", ".join(i_help))

        their_avg = sum(their.values()) / len(their) if their else None
        if my_avg is not None and their_avg is not None:
            closeness = max(0.0, 1 - abs(my_avg - their_avg) / 50)
            score += 15 * closeness
            if closeness > 0.7:
                reasons.append("Niveau global similaire")

        if p.academic_level == me.academic_level:
            score += 15
            reasons.append(f"Même parcours ({p.get_academic_level_display()})")
        else:
            score += 8
            reasons.append(f"Même filière ({p.filiere_display})")

        their_class = classes.get(p.user_id)
        if my_class and their_class == my_class:
            score += 5
            reasons.append(f"Même classe ({my_class})")

        shared = sorted(my_slots & set(avail.get(p.user_id) or []))
        if shared:
            score += min(10, 2.5 * len(shared))
            labels = [UserPreferences.slot_label(s) for s in shared[:3]]
            reasons.append(
                "Disponibles aux mêmes moments : " + ", ".join(labels)
                + (f" (+{len(shared) - 3})" if len(shared) > 3 else "")
            )

        if helps_me or i_help:
            kind = "Binôme d’entraide"
        elif common:
            kind = "Profil similaire"
        else:
            kind = "Camarade de parcours"
        results.append(
            {
                "profile": p,
                "user": p.user,
                "score": round(min(100, score)),
                "kind": kind,
                "reasons": reasons,
                "common": sorted(common),
                "group": their_class or "",
                "same_class": bool(my_class and their_class == my_class),
            }
        )
    results.sort(key=lambda r: -r["score"])
    return results if limit is None else results[:limit]


# ─── Comptes inactifs ─────────────────────────────────────


def inactive_accounts(days=30, role=""):
    """Comptes actifs sans connexion depuis `days` jours (ou jamais connectés)."""
    User = get_user_model()
    cutoff = timezone.now() - timedelta(days=days)
    qs = User.objects.filter(is_active=True).filter(
        Q(last_login__lt=cutoff) | Q(last_login__isnull=True, date_joined__lt=cutoff)
    ).select_related("profile")
    if role:
        qs = qs.filter(profile__role=role)
    from .models import UserPreferences

    qs = qs.exclude(pk__in=UserPreferences.absent_user_ids())  # absence déclarée
    now = timezone.now()
    rows = []
    for u in qs.order_by("last_login"):
        ref = u.last_login or u.date_joined
        rows.append(
            {
                "user": u,
                "never": u.last_login is None,
                "days": (now - ref).days,
            }
        )
    return rows
