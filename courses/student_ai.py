"""
IA de l'espace étudiant (binômes d'étude) :
- message d'invitation personnalisé pour proposer un binôme ;
- découpage d'un objectif commun en tâches datées pour l'espace binôme.

Même principe que `teacher_ai` : client IA commun, repli automatique sans clé,
aucun nom / identifiant / email envoyé (le prénom est réinséré côté serveur).
"""

from __future__ import annotations

from datetime import date, timedelta

from .teacher_ai import FIRST_NAME, _ask, _cached, _text

SYSTEM_TIP = "Tu tutoies l'autre étudiant(e), ton simple et sympa, comme entre camarades d'école d'ingénieurs."


# ─── 1. Message d'invitation ──────────────────────────────


def invite_facts(me, match) -> dict:
    mine, theirs = me.profile, match["profile"]
    my_skills, their_skills = set(mine.skill_list), set(theirs.skill_list)
    my_int, their_int = set(mine.interest_list), set(theirs.interest_list)
    return {
        "type_de_binome": match.get("kind"),
        "compatibilite": match.get("score"),
        "raisons": match.get("reasons") or [],
        "meme_classe": bool(match.get("same_class")),
        "competences_communes": sorted(my_skills & their_skills)[:6],
        "ses_points_forts_que_je_n_ai_pas": sorted(their_skills - my_skills)[:5],
        "mes_points_forts_que_il_n_a_pas": sorted(my_skills - their_skills)[:5],
        "interets_communs": sorted(my_int & their_int)[:6],
    }


def _invite_fallback(f):
    if f["ses_points_forts_que_je_n_ai_pas"] and f["mes_points_forts_que_il_n_a_pas"]:
        hook = (
            f"tu es à l’aise en {f['ses_points_forts_que_je_n_ai_pas'][0]} et moi en "
            f"{f['mes_points_forts_que_il_n_a_pas'][0]} : on pourrait s’entraider"
        )
    elif f["competences_communes"]:
        hook = f"on travaille tous les deux sur {', '.join(f['competences_communes'][:2])}"
    elif f["interets_communs"]:
        hook = f"on a des centres d’intérêt en commun ({', '.join(f['interets_communs'][:2])})"
    else:
        hook = "on est dans le même parcours"
    classe = " et on est dans la même classe" if f["meme_classe"] else ""
    return {
        "message": f"Salut {FIRST_NAME} ! J’ai vu que {hook}{classe}. Ça te dit qu’on forme un binôme pour réviser ensemble ?",
        "why": " · ".join(f["raisons"][:3]) or "Profil compatible avec le vôtre.",
        "source": "auto",
    }


def invite_message(me, partner, facts) -> dict:
    def build():
        prompt = (
            "Un(e) étudiant(e) veut proposer à un(e) camarade de former un binôme d'étude sur UniSphere.\n"
            f"Informations de compatibilité (anonymes) : {facts}\n\n"
            "Produis un JSON avec :\n"
            f'- "message" : 2 à 3 phrases max (300 caractères max), qui commence par "Salut {FIRST_NAME} !", '
            "s'appuie sur 1 ou 2 éléments concrets de compatibilité et finit par une proposition simple. " + SYSTEM_TIP + "\n"
            '- "why" : 1 phrase qui explique à l\'étudiant(e) pourquoi ce binôme est intéressant.'
        )
        data = _ask(prompt, temperature=0.6)
        if not data or not data.get("message"):
            return _invite_fallback(facts)
        return {"message": _text(data["message"], 300), "why": _text(data.get("why"), 300), "source": "ia"}

    result = dict(_cached(["invite", me.pk, partner.pk, facts], build))
    result["message"] = result["message"].replace(FIRST_NAME, partner.first_name or partner.username)[:300]
    return result


# ─── 2. Objectif → tâches du binôme ───────────────────────

PRIORITY = {"haute": 1, "normale": 2, "basse": 3}


def _spread_dates(n, deadline):
    """Échéances réparties entre aujourd'hui et la date limite (dernière tâche = date limite)."""
    today = date.today()
    if not deadline or deadline <= today:
        deadline = today + timedelta(days=7)
    span = (deadline - today).days
    return [today + timedelta(days=max(1, round(span * (i + 1) / n))) for i in range(n)]


def _plan_fallback(objective, deadline):
    steps = [
        (f"Rassembler les supports de cours ({objective})", 2),
        ("Lister les notions à maîtriser et se les répartir", 1),
        ("Faire chacun une fiche de synthèse de ses notions", 2),
        ("S’entraîner sur des exercices / annales", 1),
        ("Séance Meet : s’interroger mutuellement", 2),
        ("Révision finale et points à revoir", 3),
    ]
    dates = _spread_dates(len(steps), deadline)
    return {
        "tasks": [{"title": t[:200], "priority": p, "due_date": d.isoformat()} for (t, p), d in zip(steps, dates)],
        "tip": "Plan type : adaptez les tâches, puis utilisez « Répartir automatiquement ».",
        "source": "auto",
    }


def pair_task_plan(pair, objective: str, deadline: date | None) -> dict:
    objective = _text(objective, 200)

    def build():
        today = date.today()
        limit = deadline if deadline and deadline > today else today + timedelta(days=7)
        prompt = (
            "Deux étudiant(e)s en binôme d'étude ont un objectif commun.\n"
            f"Objectif : « {objective} »\nAujourd'hui : {today.isoformat()}\nDate limite : {limit.isoformat()}\n\n"
            'Produis un JSON avec "tasks" : 4 à 7 tâches concrètes et réalisables, dans l\'ordre, chacune '
            'avec "title" (80 caractères max, verbe d\'action), "priority" ("haute", "normale" ou "basse") '
            f'et "due_date" (AAAA-MM-JJ entre {today.isoformat()} et {limit.isoformat()}) ; '
            'et "tip" : 1 conseil de méthode pour travailler à deux.'
        )
        data = _ask(prompt, temperature=0.4)
        raw = data.get("tasks") if isinstance(data, dict) else None
        if not isinstance(raw, list) or not raw:
            return _plan_fallback(objective, limit)
        tasks, fallback_dates = [], _spread_dates(min(len(raw), 7), limit)
        for i, t in enumerate(raw[:7]):
            if not isinstance(t, dict) or not str(t.get("title") or "").strip():
                continue
            try:
                due = date.fromisoformat(str(t.get("due_date")))
                if not today <= due <= limit:
                    raise ValueError
            except ValueError:
                due = fallback_dates[min(i, len(fallback_dates) - 1)]
            tasks.append({
                "title": _text(t["title"], 200),
                "priority": PRIORITY.get(str(t.get("priority", "")).lower(), 2),
                "due_date": due.isoformat(),
            })
        if not tasks:
            return _plan_fallback(objective, limit)
        return {"tasks": tasks, "tip": _text(data.get("tip"), 300), "source": "ia"}

    return _cached(["plan", pair.pk, objective, str(deadline), str(date.today())], build)

