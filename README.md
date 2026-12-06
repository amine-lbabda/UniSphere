# UniSphere — Plateforme universitaire

Plateforme Django (**MVT**) pour une faculté / université (type ESPRIT).

**Rôles séparés :**
- **Étudiant** : consulte ses modules (affectés selon son **niveau scolaire**), passe les quiz, reçoit les notifications. **Ne peut pas** créer / modifier / supprimer de modules.
- **Enseignant** : responsable de ses modules — CRUD, ressources, quiz, statuts.
- **Admin** : accès Django Admin + enseignant.

---

## Démarrage

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Ouvrir : **http://127.0.0.1:8000/**  
Après connexion, redirection automatique selon le rôle (`/espace/`).

---

## Liens d’accès

| Espace | URL |
|--------|-----|
| Accueil public | http://127.0.0.1:8000/ |
| Connexion | http://127.0.0.1:8000/connexion/ |
| Redirection selon rôle | http://127.0.0.1:8000/espace/ |
| **Inscription étudiant** (choix filière/spécialité) | http://127.0.0.1:8000/inscription/ |
| **Espace étudiant** (sidebar + Chart.js) | http://127.0.0.1:8000/etudiant/ |
| Quiz étudiant | http://127.0.0.1:8000/etudiant/quiz/ |
| Résultats étudiant | http://127.0.0.1:8000/etudiant/resultats/ |
| **Espace enseignant** (sidebar + Chart.js) | http://127.0.0.1:8000/back/ |
| Étudiants de l’enseignant | http://127.0.0.1:8000/back/etudiants/ |
| **Console admin** (gère tout + Chart.js) | http://127.0.0.1:8000/console/ |
| Utilisateurs (admin) | http://127.0.0.1:8000/console/utilisateurs/ |
| Modules globaux (admin) | http://127.0.0.1:8000/console/modules/ |
| Django Admin | http://127.0.0.1:8000/admin/ |
| Permissions par rôle (admin) | http://127.0.0.1:8000/console/permissions/ |
| Historique des connexions (admin) | http://127.0.0.1:8000/console/connexions/ |
| Suivi d’activité (admin) | http://127.0.0.1:8000/console/activite/ |
| Comptes inactifs (admin) | http://127.0.0.1:8000/console/inactifs/ |
| Étudiants à accompagner (admin) | http://127.0.0.1:8000/console/accompagnement/ |
| Étudiants à accompagner (enseignant) | http://127.0.0.1:8000/back/accompagnement/ |
| Profil de compétences (étudiant) | http://127.0.0.1:8000/etudiant/competences/ |
| Recommandations (étudiant) | http://127.0.0.1:8000/etudiant/recommandations/ |
| Matching entre étudiants | http://127.0.0.1:8000/etudiant/matching/ |
| Clubs | http://127.0.0.1:8000/clubs/ |
| Événements | http://127.0.0.1:8000/events/ |

### Gestion des utilisateurs — fonctionnalités avancées

- **Gestion des permissions** : matrice rôle × fonctionnalité modifiable (`courses/permissions.py`).
- **Historique des connexions** : connexions, échecs (dont comptes désactivés) et déconnexions, avec IP et navigateur ; alerte sur les tentatives répétées.
- **Suivi de l’activité** : middleware qui journalise pages consultées et actions (`courses/middleware.py`).
- **Détection des comptes inactifs** : sans connexion depuis N jours, relance ou désactivation groupée.
- **Profil de compétences automatique**, **analyse du comportement d’apprentissage**, **détection des étudiants à accompagner**, **recommandations personnalisées** et **matching intelligent** : moteur à règles explicables dans `courses/intelligence.py`.
- **Assistant** : bulle d’aide (💬) sur toutes les pages, réponses selon le rôle (`courses/assistant.py`).
- **Recherche et filtrage** des utilisateurs : statut, parcours, compétences, tri.

### Clubs et événements

- Les clubs sont accessibles depuis `/clubs/`; les utilisateurs connectés peuvent proposer un club.
- Les événements sont accessibles depuis `/events/`; leur création et leur gestion sont réservées aux responsables de club.
- Les événements en ligne nécessitent un serveur LiveKit. Ajoutez `LIVEKIT_URL`, `LIVEKIT_API_KEY` et `LIVEKIT_API_SECRET` à l'environnement du serveur (ou au fichier `.env` placé à côté de `manage.py`). Ces valeurs ne doivent pas être publiées.

---

## Comptes démo (id / mot de passe)

### Administrateur

| Identifiant | Mot de passe | Rôle |
|-------------|--------------|------|
| `admin` | `Admin@2024` | Admin (front + back + `/admin/`) |

### Enseignants

| Identifiant | Mot de passe | Modules |
|-------------|--------------|---------|
| `enseignant` | `edu2024` | INF101, INF220, INF310 |
| `enseignant2` | `edu2024` | MAT150, ANG110 (brouillon) |

### Étudiants (parcours différents)

| Identifiant | Mot de passe | Parcours | Ex. modules affectés |
|-------------|--------------|----------|----------------------|
| `etudiant1` | `etu2024` | **1A** (TC Info) | INF101, MAT150 |
| `etudiant2` | `etu2024` | **2A** (TC Info) | INF210 |
| `etudiant3` | `etu2024` | **3IA** | IA320 (ML) |
| `etudiant4` | `etu2024` | **4A-FINTECH** | FIN410 |
| `etudiant_em` | `etu2024` | **1EM** | EM110 |
| `etudiant_gc` | `etu2024` | **1GC** | GC110 |

**Inscription libre :** http://127.0.0.1:8000/inscription/  
→ choix filière (Info / EM / GC) puis année/spécialité.

### Parcours supportés
- **Info :** 1A, 2A (TC) · 3A, 3IA · 4A/5A Fintech, DAS-info, SSA, Actuariat  
- **EM :** 1EM, 2EM, 3EM · 4A/5A OGI, MecaT, Option Air  
- **GC :** 1GC → 5GC

---

## Règles métier (rôles)

| Action | Étudiant | Enseignant |
|--------|----------|------------|
| Voir modules de son niveau | Oui | — |
| Créer / modifier / supprimer un module | **Non** | Oui (ses modules) |
| Gérer ressources & quiz | **Non** | Oui |
| Passer un quiz | Oui | Non (espace enseignant) |
| Notifications | Oui | Oui |

L’affectation des modules se fait **automatiquement** selon `academic_level` de l’étudiant = `level` du module publié.

---

## Recréer les données

```bash
python manage.py seed_demo
```
