"""
Guide UniSphere : aide à la navigation dans la plateforme (pas un assistant pédagogique).

Moteur à base de règles : chaque entrée a des mots-clés, les rôles concernés,
une réponse et un lien. La question est normalisée (minuscules, sans accents)
puis comparée aux mots-clés ; la meilleure entrée gagne.
"""

import unicodedata

from django.urls import reverse

from .models import UserProfile

S, T, A = UserProfile.Role.STUDENT, UserProfile.Role.TEACHER, UserProfile.Role.ADMIN
ALL = {S, T, A}

KNOWLEDGE = [
    {
        "keys": ["profil", "photo", "modifier mes informations", "email", "telephone", "bio"],
        "roles": ALL,
        "answer": "Vous pouvez consulter et modifier vos informations (photo, email, téléphone, compétences, centres d’intérêt) depuis votre profil.",
        "link": ("courses:profile_edit", "Modifier mon profil"),
    },
    {
        "keys": ["mot de passe", "password", "oublie"],
        "roles": ALL,
        "answer": "Pour changer de mot de passe, contactez l’administrateur : il peut le réinitialiser depuis la fiche utilisateur.",
        "link": None,
    },
    {
        "keys": ["module", "cours", "catalogue", "inscri"],
        "roles": {S},
        "answer": "Vos modules sont affectés automatiquement selon votre parcours. Retrouvez-les dans le catalogue.",
        "link": ("courses:front_catalog", "Ouvrir le catalogue"),
    },
    {
        "keys": ["quiz", "examen", "test", "evaluation"],
        "roles": {S},
        "answer": "La liste des quiz disponibles (et leurs échéances) se trouve dans la rubrique Quiz. Vos scores sont visibles dans Résultats.",
        "link": ("courses:student_quizzes", "Voir mes quiz"),
    },
    {
        "keys": ["resultat", "note", "score", "moyenne"],
        "roles": {S},
        "answer": "Tous vos résultats aux quiz sont regroupés dans la page Résultats.",
        "link": ("courses:student_results", "Voir mes résultats"),
    },
    {
        "keys": ["ressource", "pdf", "video", "support", "document"],
        "roles": {S},
        "answer": "Les supports de cours publiés pour votre parcours sont dans la rubrique Ressources.",
        "link": ("courses:student_resources", "Ouvrir les ressources"),
    },
    {
        "keys": ["importer", "import", "excel", "csv", "en masse"],
        "roles": {A},
        "answer": "Utilisateurs → Import en masse : déposez un fichier Excel ou CSV, vérifiez l’aperçu puis créez les comptes (invitations envoyées automatiquement).",
        "link": ("courses:admin_users_import", "Import en masse"),
    },
    {
        "keys": ["audit", "journal", "qui a", "historique admin"],
        "roles": {A},
        "answer": "Journal d’audit : toutes les actions d’administration, avec l’avant / après.",
        "link": ("courses:admin_audit", "Journal d’audit"),
    },
    {
        "keys": ["verrouill", "securite", "attaque", "intrusion", "debloquer"],
        "roles": {A},
        "answer": "Centre de sécurité : comptes verrouillés (déverrouillage en un clic), IP suspectes et alertes de connexion.",
        "link": ("courses:admin_security", "Centre de sécurité"),
    },
    {
        "keys": ["groupe", "classe", "repartir"],
        "roles": {A},
        "answer": "Groupes / classes : créez des groupes, répartissez automatiquement les étudiants et rattachez des enseignants.",
        "link": ("courses:admin_groups", "Groupes / classes"),
    },
    {
        "keys": ["supprimer mon compte", "suppression", "rgpd", "anonymis"],
        "roles": ALL,
        "answer": "Un compte ne peut pas être supprimé par son titulaire. Seule l’administration peut anonymiser les comptes inactifs (Données personnelles). Vous pouvez télécharger vos données depuis Paramètres → Mes données.",
        "link": ("courses:settings", "Mes données"),
    },
    {
        "keys": ["presence", "appel", "feuille", "scanner", "examen"],
        "roles": {T, A},
        "answer": "Présence → ouvrez une séance, puis scannez la carte étudiant avec votre téléphone : l’étudiant est ajouté automatiquement. Feuille téléchargeable en PDF.",
        "link": ("courses:back_attendance", "Feuilles de présence"),
    },
    {
        "keys": ["annonce", "prevenir", "informer", "message groupe"],
        "roles": {T, A},
        "answer": "Annonces → choisissez un groupe (filière, parcours, étudiants en difficulté…) : chacun reçoit une notification.",
        "link": ("courses:back_announcements", "Envoyer une annonce"),
    },
    {
        "keys": ["suivi", "note privee", "encourager", "fiche etudiant", "mes etudiants"],
        "roles": {T, A},
        "answer": "Étudiants → ouvrez la fiche d’un étudiant : statut de suivi, notes privées et message d’encouragement.",
        "link": ("courses:back_students", "Mes étudiants"),
    },
    {
        "keys": ["statistique", "graphique", "taux"],
        "roles": {T, A},
        "answer": "Statistiques → activité, accompagnement et taux de présence de vos étudiants.",
        "link": ("courses:back_stats", "Statistiques"),
    },
    {
        "keys": ["permanence", "bureau", "grade", "departement", "specialite"],
        "roles": {T},
        "answer": "Profil → Modifier : renseignez département, grade, spécialités, bureau et permanences.",
        "link": ("courses:profile_edit", "Mon profil professionnel"),
    },
    {
        "keys": ["carte", "carte etudiant", "identite", "badge"],
        "roles": {S},
        "answer": "Votre carte étudiant numérique (QR code sécurisé, renouvelé chaque minute) est dans « Ma carte étudiant ».",
        "link": ("courses:student_card", "Ma carte étudiant"),
    },
    {
        "keys": ["absence", "absent", "stage", "malade", "conge", "vacances"],
        "roles": ALL,
        "answer": "Paramètres → Mode absence : indiquez le motif et la date de retour, tout reprend automatiquement ensuite.",
        "link": ("courses:settings", "Mode absence"),
    },
    {
        "keys": ["dyslexie", "contraste", "lecture vocale", "lire la page", "accessibilite", "voix"],
        "roles": ALL,
        "answer": "Paramètres → Accessibilité : police pour la dyslexie, contraste élevé et lecture vocale (Alt + L).",
        "link": ("courses:settings", "Accessibilité"),
    },
    {
        "keys": ["parametre", "reglage", "theme", "couleur", "sombre", "apparence", "taille du texte"],
        "roles": ALL,
        "answer": "Dans Paramètres → Apparence, choisissez le thème (clair, étude ou automatique), la couleur et la taille du texte.",
        "link": ("courses:settings", "Ouvrir les paramètres"),
    },
    {
        "keys": ["securi", "mot de passe", "appareil", "pirat", "session", "deconnecter"],
        "roles": ALL,
        "answer": "Paramètres → Sécurité affiche votre score de sécurité, vos appareils connectés et permet de changer votre mot de passe.",
        "link": ("courses:settings", "Sécuriser mon compte"),
    },
    {
        "keys": ["disponib", "creneau", "horaire", "invisible", "confidential", "donnees", "export"],
        "roles": {S},
        "answer": "Paramètres → Binômes & confidentialité : vos créneaux disponibles, votre visibilité dans le matching et l’export de vos données.",
        "link": ("courses:settings", "Mes préférences"),
    },
    {
        "keys": ["binome", "equipe", "groupe", "camarade", "matching", "coequipier", "partenaire"],
        "roles": {S},
        "answer": "Le matching intelligent vous propose des camarades compatibles (intérêts communs, entraide sur les modules).",
        "link": ("courses:student_matching", "Trouver un binôme"),
    },
    {
        "keys": ["notification", "alerte", "message"],
        "roles": ALL,
        "answer": "Vos notifications (nouveaux modules, échéances…) sont accessibles via la cloche en haut à droite.",
        "link": ("courses:front_notifications", "Mes notifications"),
    },
    {
        "keys": ["creer un module", "nouveau module", "ajouter un cours", "module", "cours"],
        "roles": {T},
        "answer": "Créez et gérez vos modules depuis l’espace enseignant, rubrique Modules.",
        "link": ("courses:back_course_create", "Créer un module"),
    },
    {
        "keys": ["quiz", "question", "evaluation"],
        "roles": {T},
        "answer": "Créez un quiz depuis la page Quiz, puis ajoutez-y des questions avant de le publier.",
        "link": ("courses:back_quizzes", "Gérer les quiz"),
    },
    {
        "keys": ["ressource", "pdf", "video", "support", "document"],
        "roles": {T},
        "answer": "La bibliothèque de ressources permet d’ajouter, programmer et masquer vos supports.",
        "link": ("courses:back_resource_library", "Bibliothèque de ressources"),
    },
    {
        "keys": ["etudiant", "accompagnement", "difficulte", "suivi", "risque"],
        "roles": {T},
        "answer": "La page Étudiants liste vos inscrits avec un indicateur d’accompagnement (étudiants en difficulté ou inactifs).",
        "link": ("courses:back_students", "Mes étudiants"),
    },
    {
        "keys": ["utilisateur", "ajouter", "compte", "supprimer", "crud"],
        "roles": {A},
        "answer": "La gestion des comptes (ajout, modification, suppression, activation) se fait depuis Users.",
        "link": ("courses:admin_users", "Gérer les utilisateurs"),
    },
    {
        "keys": ["permission", "droit", "acces", "role"],
        "roles": {A},
        "answer": "La matrice des permissions permet d’autoriser ou retirer chaque fonctionnalité par rôle.",
        "link": ("courses:admin_permissions", "Gérer les permissions"),
    },
    {
        "keys": ["connexion", "historique", "login", "ip"],
        "roles": {A},
        "answer": "L’historique des connexions (réussies, échouées, déconnexions) est disponible dans la console.",
        "link": ("courses:admin_login_history", "Historique des connexions"),
    },
    {
        "keys": ["inactif", "dormant", "desactiver"],
        "roles": {A},
        "answer": "La détection des comptes inactifs liste les comptes sans connexion depuis N jours, avec désactivation groupée.",
        "link": ("courses:admin_inactive_users", "Comptes inactifs"),
    },
    {
        "keys": ["statistique", "dashboard", "tableau de bord", "chiffre"],
        "roles": {A},
        "answer": "Le tableau de bord de la console présente les statistiques globales de la plateforme.",
        "link": ("courses:admin_dashboard", "Tableau de bord"),
    },
]

ROLE_HOME_TIPS = {
    S: [
        "Où sont mes quiz ?",
        "Trouver un binôme",
        "Changer mon thème",
        "Sécuriser mon compte",
    ],
    T: ["Créer un module", "Ajouter une ressource", "Étudiants en difficulté"],
    A: [
        "Gérer les permissions",
        "Comptes inactifs",
        "Historique des connexions",
        "Étudiants à accompagner",
    ],
}

GREETINGS = ("bonjour", "salut", "hello", "bonsoir", "hi", "coucou")


def _norm(text):
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _role(user):
    from .roles import get_profile

    if user.is_superuser:
        return A
    profile = get_profile(user)
    return profile.role if profile else S


def answer(user, question):
    role = _role(user)
    q = _norm(question).strip()
    if not q:
        return {"answer": "Posez-moi une question sur la plateforme 🙂", "links": []}
    if any(q.startswith(g) for g in GREETINGS) and len(q) < 20:
        name = user.first_name or user.username
        return {
            "answer": f"Bonjour {name} ! Je peux vous guider dans UniSphere. Essayez par exemple :",
            "links": [],
            "suggestions": ROLE_HOME_TIPS.get(role, []),
        }

    best, best_score = None, 0
    for entry in KNOWLEDGE:
        if role not in entry["roles"]:
            continue
        score = sum(len(k) for k in entry["keys"] if _norm(k) in q)
        if score > best_score:
            best, best_score = entry, score

    if not best:
        return {
            "answer": "Je n’ai pas trouvé de réponse précise. Voici ce que je peux vous aider à faire :",
            "links": [],
            "suggestions": ROLE_HOME_TIPS.get(role, []),
        }
    links = []
    if best["link"]:
        url_name, label = best["link"]
        links.append({"url": reverse(url_name), "label": label})
    return {"answer": best["answer"], "links": links}


def suggestions_for(user):
    return ROLE_HOME_TIPS.get(_role(user), [])
