"""
IA de la console admin (gestion des utilisateurs) :
- recherche d'utilisateurs en langage naturel → filtres de la liste ;
- analyse de la sécurité (tentatives échouées, alertes, verrouillages).

Même principe que `teacher_ai` : client IA commun, repli automatique sans clé.
Aucune adresse IP, aucun identifiant ni email n'est envoyé : seulement la
phrase de l'admin, la liste des filtres possibles et des compteurs.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import timedelta

from django.utils import timezone

from .teacher_ai import _ask, _cached, _list, _text

ROLES = {"student": "Étudiant", "teacher": "Enseignant", "admin": "Administrateur"}
STATUSES = {"active": "Actif", "inactive": "Désactivé", "never": "Jamais connecté"}
SORTS = {"": "Plus récents", "name": "Nom", "last_login": "Dernière connexion", "oldest": "Plus anciens"}


def _plain(text):
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


# ─── 1. Recherche en langage naturel ──────────────────────


def _search_fallback(query, programs, groups):
    """Analyse par mots-clés (sans IA)."""
    plain = _plain(query)
    params, used = {}, set()

    def take(words, key, value):
        for w in words:
            if re.search(rf"\b{w}", plain):
                params.setdefault(key, value)
                for found in re.findall(rf"\b{w}\w*", plain):
                    used.update(found.split())  # « jamais connectes » → « jamais », « connectes »
                return True
        return False

    take(["etudiant"], "role", "student")
    take(["enseignant", "prof"], "role", "teacher")
    take(["admin"], "role", "admin")
    take(["jamais connecte", "jamais"], "status", "never") or take(["desactiv", "bloque", "suspendu"], "status", "inactive") \
        or take(["actif"], "status", "active")
    take(["ordre alphabetique", "par nom", "alphabet"], "sort", "name")
    take(["derniere connexion", "recemment connecte"], "sort", "last_login")
    take(["plus ancien", "anciens"], "sort", "oldest")
    tokens = re.findall(r"[a-z0-9-]+", plain)
    group_by_name = {_plain(n): pk for pk, n in groups}
    program_codes = {_plain(c): c for c, _ in programs}
    for tok in tokens:
        # Un code de parcours (« 3IA ») désigne le parcours ; un nom de classe (« 3IA2 ») la classe.
        if tok in program_codes and "level" not in params:
            params["level"] = program_codes[tok]
            used.add(tok)
        elif tok in group_by_name and "group" not in params:
            params["group"] = str(group_by_name[tok])
            used.add(tok)
    stop = {"les", "des", "de", "du", "la", "le", "en", "et", "qui", "sont", "tous", "toutes", "liste", "montre",
            "moi", "affiche", "cherche", "trouve", "comptes", "compte", "utilisateurs", "utilisateur", "dans",
            "avec", "pas", "ne", "se", "ont", "par", "trie", "tries", "classe", "parcours", "groupe", "s",
            "connaissent", "connait", "maitrisent", "maitrise", "savent", "fort", "forts", "fortes", "competence",
            "competences", "ayant", "nom", "ordre"}
    rest = [t for t in tokens if t not in used and t not in stop and len(t) > 1 and not any(t.startswith(u) for u in used)]
    if rest:
        params["q"] = " ".join(rest[:3])
    return params


def _clean(params, programs, groups):
    out = {}
    if params.get("role") in ROLES:
        out["role"] = params["role"]
    if params.get("status") in STATUSES:
        out["status"] = params["status"]
    if params.get("level") in {c for c, _ in programs}:
        out["level"] = params["level"]
    if str(params.get("group") or "") in {str(pk) for pk, _ in groups}:
        out["group"] = str(params["group"])
    if params.get("sort") in SORTS and params.get("sort"):
        out["sort"] = params["sort"]
    q = _text(params.get("q"), 60)
    if q:
        out["q"] = q
    return out


def explain_filters(params, programs, groups):
    labels = dict(programs)
    names = {str(pk): n for pk, n in groups}
    parts = []
    if "role" in params:
        parts.append(f"rôle : {ROLES[params['role']]}")
    if "status" in params:
        parts.append(f"statut : {STATUSES[params['status']]}")
    if "level" in params:
        parts.append(f"parcours : {labels[params['level']]}")
    if "group" in params:
        parts.append(f"classe : {names[params['group']]}")
    if "q" in params:
        parts.append(f"texte : « {params['q']} »")
    if "sort" in params:
        parts.append(f"tri : {SORTS[params['sort']]}")
    return " · ".join(parts) or "aucun filtre reconnu : tous les utilisateurs"


def parse_user_search(query: str, programs, groups) -> dict:
    query = _text(query, 200)

    def build():
        prompt = (
            "Un administrateur décrit en français les utilisateurs qu'il cherche. Traduis sa demande en filtres.\n"
            f"Demande : « {query} »\n\n"
            f"role possibles : {ROLES}\nstatus possibles : {STATUSES}\n"
            f"level (parcours) possibles : {dict(programs)}\n"
            f"group (classes de l'année, valeur = identifiant) : { {str(pk): n for pk, n in groups} }\n"
            f"sort possibles : {SORTS}\n"
            'Produis un JSON avec uniquement les clés utiles parmi "role", "status", "level", "group", "sort" '
            'et "q" (mots à chercher dans nom/email/compétences, seulement si la demande en contient). '
            "N'utilise que les valeurs listées ; omets une clé si la demande ne la précise pas."
        )
        data = _ask(prompt, temperature=0)
        if isinstance(data, dict) and data:
            return {"params": _clean(data, programs, groups), "source": "ia"}
        return {"params": _clean(_search_fallback(query, programs, groups), programs, groups), "source": "auto"}

    result = dict(_cached(["usersearch", query, programs, groups], build))
    result["explanation"] = explain_filters(result["params"], programs, groups)
    return result


# ─── 2. Analyse de la sécurité ────────────────────────────


def security_facts() -> dict:
    from . import admin_tools
    from .models import AccountLock, LoginAlert, LoginHistory

    now = timezone.now()
    day, week = now - timedelta(hours=24), now - timedelta(days=7)
    failed_week = LoginHistory.objects.filter(event=LoginHistory.Event.FAILED, created_at__gte=week)
    failed_day = failed_week.filter(created_at__gte=day)
    per_ip = Counter(failed_day.exclude(ip_address__isnull=True).values_list("ip_address", flat=True))
    hours = Counter(timezone.localtime(t).hour for t in failed_day.values_list("created_at", flat=True))
    reasons = Counter(r for rs in LoginAlert.objects.filter(created_at__gte=week).values_list("reasons", flat=True)
                      for r in (rs or []))
    return {
        "echecs_connexion_24h": failed_day.count(),
        "echecs_connexion_7j": failed_week.count(),
        "comptes_vises_24h": failed_day.values("username").distinct().count(),
        "echecs_sur_identifiants_inexistants_24h": failed_day.filter(user__isnull=True).count(),
        "adresses_ip_au_dessus_du_seuil_24h": sum(1 for n in per_ip.values() if n >= admin_tools.LOCK_MAX_FAILURES),
        "max_echecs_meme_ip_24h": max(per_ip.values(), default=0),
        "heure_de_pointe_des_echecs": f"{hours.most_common(1)[0][0]}h" if hours else None,
        "comptes_verrouilles_maintenant": AccountLock.objects.filter(locked_until__gt=now).count(),
        "alertes_a_verifier": LoginAlert.objects.filter(status=LoginAlert.Status.PENDING).count(),
        "connexions_bloquees_par_les_utilisateurs_30j": LoginAlert.objects.filter(
            status=LoginAlert.Status.BLOCKED, created_at__gte=now - timedelta(days=30)).count(),
        "motifs_des_alertes_7j": dict(Counter({_motif(k): v for k, v in reasons.items()}).most_common(5)),
        "politique": {
            "echecs_avant_verrouillage": admin_tools.LOCK_MAX_FAILURES,
            "fenetre_minutes": int(admin_tools.LOCK_WINDOW.total_seconds() // 60),
            "duree_verrouillage_minutes": int(admin_tools.LOCK_DURATION.total_seconds() // 60),
        },
    }


def _motif(reason: str) -> str:
    """Motif d'alerte sans détail identifiant (IP, appareil exact…)."""
    return re.sub(r"\s*[:(].*$", "", str(reason)).strip()[:60] or "Autre"


def _security_fallback(f):
    level, findings, actions = "faible", [], []
    if f["adresses_ip_au_dessus_du_seuil_24h"]:
        level = "élevé"
        findings.append(f"{f['adresses_ip_au_dessus_du_seuil_24h']} adresse(s) IP dépassent le seuil d’échecs sur 24 h "
                        f"(jusqu’à {f['max_echecs_meme_ip_24h']} tentatives).")
        actions.append("Examiner le tableau « Adresses IP suspectes » et vérifier les comptes visés.")
    if f["echecs_sur_identifiants_inexistants_24h"] >= 5:
        level = "élevé" if level == "élevé" else "modéré"
        findings.append(f"{f['echecs_sur_identifiants_inexistants_24h']} tentatives sur des identifiants inexistants : "
                        "signe possible d’énumération de comptes.")
    if f["comptes_verrouilles_maintenant"]:
        level = "élevé" if level == "élevé" else "modéré"
        findings.append(f"{f['comptes_verrouilles_maintenant']} compte(s) verrouillé(s) en ce moment.")
        actions.append("Contacter les titulaires avant de déverrouiller leur compte.")
    if f["alertes_a_verifier"]:
        findings.append(f"{f['alertes_a_verifier']} alerte(s) de connexion inhabituelle en attente de réponse.")
        actions.append("Relancer les utilisateurs dont l’alerte n’a pas été confirmée.")
    if f["connexions_bloquees_par_les_utilisateurs_30j"]:
        level = "élevé" if level == "élevé" else "modéré"
        findings.append(f"{f['connexions_bloquees_par_les_utilisateurs_30j']} connexion(s) bloquée(s) par les utilisateurs "
                        "sur 30 jours : comptes potentiellement compromis.")
        actions.append("Vérifier que ces utilisateurs ont changé leur mot de passe et activé Face ID.")
    if not findings:
        findings.append(f"{f['echecs_connexion_24h']} échec(s) de connexion sur 24 h : activité normale.")
    if not actions:
        actions.append("Aucune action urgente. Rappelez les bonnes pratiques de mot de passe aux utilisateurs.")
    return {
        "level": level,
        "summary": {"faible": "Situation calme.", "modéré": "Quelques signaux à surveiller.",
                    "élevé": "Activité suspecte : à traiter rapidement."}[level],
        "findings": findings[:5],
        "actions": actions[:4],
        "source": "auto",
    }


def security_summary(facts) -> dict:
    def build():
        prompt = (
            "Tu aides l'administrateur d'une plateforme universitaire à lire ses indicateurs de sécurité "
            "(authentification). Indicateurs anonymes :\n"
            f"{facts}\n\n"
            'Produis un JSON avec "level" ("faible", "modéré" ou "élevé"), "summary" (1 phrase), '
            '"findings" (2 à 5 constats chiffrés tirés UNIQUEMENT des indicateurs) et "actions" '
            "(2 à 4 actions concrètes, réalisables dans la console : déverrouiller, contacter, vérifier les alertes…)."
        )
        data = _ask(prompt, temperature=0.2)
        if not data or not data.get("summary"):
            return _security_fallback(facts)
        level = str(data.get("level", "")).lower()
        return {
            "level": level if level in ("faible", "modéré", "élevé") else _security_fallback(facts)["level"],
            "summary": _text(data.get("summary"), 300),
            "findings": _list(data.get("findings"), 5) or _security_fallback(facts)["findings"],
            "actions": _list(data.get("actions"), 4) or _security_fallback(facts)["actions"],
            "source": "ia",
        }

    return _cached(["security", facts], build)
