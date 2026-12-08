"""
IA de l'espace enseignant (gestion des utilisateurs) :
- analyse d'un étudiant suivi + brouillon de message bienveillant ;
- rédaction d'annonces à partir de quelques mots ;
- synthèse de la classe sur la page Statistiques.

Réutilise le client commun `llm` (compatible OpenAI, Groq par défaut).
Sans clé API ou si l'IA ne répond pas, un résultat automatique (règles) est renvoyé :
l'enseignant obtient toujours une réponse, marquée « source: auto ».

Confidentialité : aucun nom, identifiant ni email n'est envoyé à l'IA,
uniquement des indicateurs chiffrés. Le prénom est réinséré côté serveur.
"""

from __future__ import annotations

import hashlib
import json

from django.core.cache import cache

try:
    from . import llm  # client IA commun (compatible OpenAI)
except ImportError:  # version sans client IA : repli automatique
    llm = None

CACHE_SECONDS = 600
FIRST_NAME = "{prenom}"

SYSTEM = (
    "Tu es l'assistant pédagogique d'un enseignant d'ESPRIT (école d'ingénieurs, Tunisie) "
    "sur la plateforme UniSphere. Tu réponds en français clair, bienveillant et concret. "
    "Tu ne connais pas l'identité des étudiants : n'invente ni nom ni détail personnel. "
    "Réponds UNIQUEMENT avec un objet JSON valide, sans texte autour."
)


def ai_enabled() -> bool:
    return llm is not None and llm.llm_configured()


def _chat_json(system, prompt, **kw):
    return llm.chat_json(system, prompt, **kw)


def _cached(key_parts, build):
    key = "teacher_ai:" + hashlib.sha256(json.dumps(key_parts, sort_keys=True, default=str).encode()).hexdigest()
    hit = cache.get(key)
    if hit is not None:
        return hit
    value = build()
    if value.get("source") == "ia":  # on ne met en cache que les vraies réponses IA
        cache.set(key, value, CACHE_SECONDS)
    return value


def _ask(prompt: str, temperature: float = 0.4):
    if not ai_enabled():
        return None
    try:
        return _chat_json(SYSTEM, prompt, temperature=temperature)
    except Exception:  # réseau, quota… : repli automatique
        return None


def _text(value, limit):
    return str(value or "").strip()[:limit]


def _list(value, limit=5, size=200):
    if not isinstance(value, list):
        return []
    return [_text(v, size) for v in value if str(v or "").strip()][:limit]


# ─── 1. Analyse d'un étudiant ─────────────────────────────


def student_facts(row, attendance, logins_30, absent=False) -> dict:
    """Indicateurs anonymes d'un étudiant (ce qui est envoyé à l'IA)."""
    b, s = row["behavior"], row["support"]
    return {
        "parcours": row["profile"].get_academic_level_display() if row["profile"].academic_level else "—",
        "jours_sans_activite": b.get("days_since"),
        "connexions_30_jours": logins_30,
        "moyenne_quiz": b.get("avg_score"),
        "taux_reussite_quiz": b.get("pass_rate"),
        "tentatives_quiz": b.get("attempts"),
        "tendance_resultats_points": b.get("trend"),
        "presences": f"{attendance['present']}/{attendance['sessions']} séances",
        "score_risque_regles": s.get("score"),
        "niveau_risque_regles": s.get("level"),
        "signaux": s.get("reasons") or [],
        "en_absence_declaree": absent,
        "statut_suivi": row["followup"].get_status_display() if row.get("followup") else "Aucun",
    }


def _student_fallback(facts):
    score = facts["score_risque_regles"] or 0
    signals = facts["signaux"]
    if score >= 60:
        summary = "Situation préoccupante : plusieurs signaux de décrochage se cumulent."
        tone = "Prendre contact rapidement"
    elif score >= 30:
        summary = "Situation à surveiller : quelques signaux d’alerte apparaissent."
        tone = "Faire un point dans la semaine"
    else:
        summary = "Situation globalement saine : rien d’alarmant à ce jour."
        tone = "Encourager et garder le contact"
    actions = [tone]
    if facts["jours_sans_activite"] and facts["jours_sans_activite"] > 10:
        actions.append("Envoyer un message de relance personnalisé")
    if facts["moyenne_quiz"] is not None and facts["moyenne_quiz"] < 60:
        actions.append("Proposer une séance de soutien sur les notions fragiles")
    present, _, rest = facts["presences"].partition("/")
    if present == "0" and not rest.startswith("0 "):
        actions.append("Vérifier les absences aux séances")
    if score >= 30:
        message = (
            f"Bonjour {FIRST_NAME}, je voulais prendre de vos nouvelles. "
            "J’ai remarqué que vous étiez un peu moins présent(e) ces derniers temps : "
            "si quelque chose vous bloque, venez me voir ou répondez-moi, on trouvera une solution ensemble."
        )
    else:
        message = (
            f"Bonjour {FIRST_NAME}, bravo pour votre régularité ! "
            "Continuez ainsi, et n’hésitez pas si vous avez des questions."
        )
    return {
        "summary": summary,
        "explanation": " · ".join(signals) if signals else "Aucun signal d’alerte détecté.",
        "actions": actions[:4],
        "message": message,
        "source": "auto",
    }


def student_insight(teacher, student, facts) -> dict:
    def build():
        prompt = (
            "Voici les indicateurs anonymisés d'un étudiant que suit l'enseignant :\n"
            f"{json.dumps(facts, ensure_ascii=False, default=str)}\n\n"
            "Produis un JSON avec les clés :\n"
            '- "summary" : 1 phrase sur sa situation globale ;\n'
            '- "explanation" : 1 à 2 phrases expliquant le niveau de risque à partir des indicateurs ;\n'
            '- "actions" : liste de 2 à 4 actions concrètes et réalistes pour l\'enseignant ;\n'
            '- "message" : un message court (3 phrases max), chaleureux et non culpabilisant, '
            f'adressé à l\'étudiant en le vouvoyant, qui commence par "Bonjour {FIRST_NAME},".\n'
            "Si l'étudiant est en absence déclarée (stage, maladie…), ne le relance pas : propose de reprendre contact à son retour."
        )
        data = _ask(prompt)
        if not data or not data.get("summary"):
            return _student_fallback(facts)
        return {
            "summary": _text(data.get("summary"), 300),
            "explanation": _text(data.get("explanation"), 500),
            "actions": _list(data.get("actions"), 4) or _student_fallback(facts)["actions"],
            "message": _text(data.get("message"), 800) or _student_fallback(facts)["message"],
            "source": "ia",
        }

    result = dict(_cached(["student", teacher.pk, student.pk, facts], build))
    first = student.first_name or student.username
    result["message"] = result["message"].replace(FIRST_NAME, first)
    return result


# ─── 2. Rédaction d'une annonce ───────────────────────────

TONES = {
    "neutre": "neutre et professionnel",
    "chaleureux": "chaleureux et encourageant",
    "urgent": "ferme et clair, pour une information urgente",
}


def _announcement_fallback(idea, audience, level):
    idea = idea.strip().rstrip(".")
    title = idea[:1].upper() + idea[1:80]
    prefix = {"deadline": "⏰ Rappel d’échéance : ", "warning": "⚠️ Information importante : "}.get(level, "")
    message = (
        f"Bonjour à toutes et à tous,\n\n{prefix}{idea[:1].upper() + idea[1:]}.\n\n"
        "Merci d’en prendre note. Pour toute question, n’hésitez pas à me contacter.\n\nBonne journée !"
    )
    return {"title": title, "message": message, "source": "auto"}


def announcement_draft(teacher, idea: str, tone: str = "neutre", audience: str = "", level: str = "info") -> dict:
    idea = _text(idea, 400)
    tone_label = TONES.get(tone, TONES["neutre"])

    def build():
        prompt = (
            "L'enseignant veut envoyer une annonce à ses étudiants via les notifications de la plateforme.\n"
            f"Idée en quelques mots : « {idea} »\n"
            f"Destinataires : {audience or 'ses étudiants'}\n"
            f"Type : {level} (info, warning = important, deadline = échéance)\n"
            f"Ton souhaité : {tone_label}\n\n"
            'Produis un JSON avec "title" (60 caractères max, sans emoji au début) et '
            '"message" (80 à 160 mots, vouvoiement collectif, structuré en courts paragraphes, '
            "sans signature car elle est ajoutée automatiquement). N'invente aucune date, heure ou salle "
            "qui ne figure pas dans l'idée : si une information manque, écris [à préciser]."
        )
        data = _ask(prompt, temperature=0.5)
        if not data or not data.get("message"):
            return _announcement_fallback(idea, audience, level)
        return {
            "title": _text(data.get("title"), 150) or _announcement_fallback(idea, audience, level)["title"],
            "message": _text(data.get("message"), 1500),
            "source": "ia",
        }

    return _cached(["announce", teacher.pk, idea, tone, audience, level], build)


# ─── 3. Synthèse de la classe ─────────────────────────────


def class_facts(kpi, risk, attendance_rates, logins_by_week) -> dict:
    return {
        "etudiants": kpi["total"],
        "actifs": kpi["active"],
        "inactifs": kpi["inactive"],
        "pourcentage_actifs": kpi["active_pct"],
        "a_accompagner": kpi["support"],
        "en_absence_declaree": kpi["absent"],
        "suivi": {"a_contacter": kpi["to_contact"], "en_cours": kpi["in_progress"], "resolus": kpi["resolved"]},
        "seances_de_presence": kpi["sessions"],
        "taux_presence_moyen": kpi["avg_rate"],
        "taux_presence_dernieres_seances": attendance_rates,
        "connexions_par_semaine_8_semaines": logins_by_week,
        "repartition_risque": {label: n for label, n, _ in risk},
    }


def _class_fallback(f):
    highlights = [
        f"{f['actifs']} étudiant(s) actif(s) sur {f['etudiants']} ({f['pourcentage_actifs']} %).",
    ]
    if f["taux_presence_moyen"] is not None:
        highlights.append(f"Taux de présence moyen : {f['taux_presence_moyen']} % sur {f['seances_de_presence']} séance(s).")
    weeks = f["connexions_par_semaine_8_semaines"]
    if len(weeks) >= 2 and weeks[-2]:
        delta = round(100 * (weeks[-1] - weeks[-2]) / weeks[-2])
        highlights.append(f"Connexions cette semaine : {weeks[-1]} ({'+' if delta >= 0 else ''}{delta} % vs semaine précédente).")
    recos = []
    if f["a_accompagner"]:
        recos.append(f"Contacter en priorité les {f['a_accompagner']} étudiant(s) à accompagner (page Accompagnement).")
    if f["inactifs"]:
        recos.append(f"Relancer les {f['inactifs']} étudiant(s) inactif(s) par une annonce ciblée.")
    if f["taux_presence_moyen"] is not None and f["taux_presence_moyen"] < 70:
        recos.append("La présence est en dessous de 70 % : rappeler l’importance des séances.")
    if not recos:
        recos.append("Rien d’urgent : pensez à féliciter la classe pour sa régularité.")
    worries = []
    if f["a_accompagner"] > max(2, f["etudiants"] // 5):
        worries.append("beaucoup d’étudiants à accompagner")
    if f["taux_presence_moyen"] is not None and f["taux_presence_moyen"] < 50:
        worries.append("présence faible")
    if f["etudiants"] and f["pourcentage_actifs"] < 50:
        worries.append("moins de la moitié des étudiants actifs")
    return {
        "summary": ("Classe à surveiller : " + ", ".join(worries) + ".") if worries else "Classe globalement stable.",
        "highlights": highlights,
        "recommendations": recos[:4],
        "source": "auto",
    }


def class_summary(teacher, facts) -> dict:
    def build():
        prompt = (
            "Voici les indicateurs anonymisés de la classe d'un enseignant :\n"
            f"{json.dumps(facts, ensure_ascii=False, default=str)}\n\n"
            'Produis un JSON avec "summary" (1 à 2 phrases de bilan), "highlights" (2 à 4 constats chiffrés '
            'tirés UNIQUEMENT des indicateurs fournis) et "recommendations" (2 à 4 actions concrètes pour '
            "l'enseignant cette semaine)."
        )
        data = _ask(prompt)
        if not data or not data.get("summary"):
            return _class_fallback(facts)
        return {
            "summary": _text(data.get("summary"), 400),
            "highlights": _list(data.get("highlights"), 4) or _class_fallback(facts)["highlights"],
            "recommendations": _list(data.get("recommendations"), 4) or _class_fallback(facts)["recommendations"],
            "source": "ia",
        }

    return _cached(["class", teacher.pk, facts], build)
