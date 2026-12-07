# UniSphere — Plateforme universitaire

Plateforme Django (**MVT**) pour une faculté / université (type ESPRIT) : cours et ressources,
gestion des utilisateurs, sécurité, clubs, événements et boîte à idées, réunis dans un même portail.

**Trois espaces, trois rôles :**
- **Étudiant** — *Digital Student Desk* (`/etudiant/`) : ses modules (affectés selon sa **classe**), quiz, rendus, progression, certificats, clubs, événements, idées, binômes.
- **Enseignant** — *Academic Studio* (`/back/`) : ses modules (CRUD), chapitres, ressources, quiz (dont quiz IA), corrections, suivi de **ses** étudiants. Il ne voit que les classes que l’admin lui a affectées.
- **Admin** — *Academic Control Center* (`/console/`) : comptes, sécurité, classes, affectations, supervision des modules, validation des clubs, événements et idées, + Django Admin.

---

## Sommaire

1. [Démarrage](#démarrage)
2. [Vue d’ensemble commune (tableaux de bord)](#vue-densemble-commune-tableaux-de-bord)
3. [Les parties du projet](#les-parties-du-projet)
4. [Synchronisation Utilisateurs ↔ Cours](#synchronisation-utilisateurs--cours)
5. [Liens d’accès](#liens-daccès)
6. [Comptes démo](#comptes-démo-id--mot-de-passe)
7. [Règles métier](#règles-métier-rôles)
8. [Tests](#tests)
9. [Structure du code](#structure-du-code)

---

## Démarrage

Prérequis : Python 3.12+ (testé avec 3.14).

```bash
# 1. Environnement (au choix)
uv sync                                  # crée .venv à partir de pyproject.toml / uv.lock
# ou : python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt

# 2. Base de données + données de démonstration
python manage.py migrate
python manage.py seed_demo               # comptes, classes, modules, groupes, profils enseignants

# 3. Vérifier que comptes et cours sont alignés
python manage.py check_sync

# 4. Lancer
python manage.py runserver
```

Ouvrir **http://127.0.0.1:8000/** puis se connecter : redirection automatique vers l’espace du rôle (`/espace/`).

Sous Windows avec l’environnement `uv`, remplacez `python` par `.venv\Scripts\python.exe`
(ex. `.venv\Scripts\python.exe manage.py runserver 8001`).

### Configuration (`.env`, facultatif)

Copiez `.env.example` en `.env` à côté de `manage.py`. **Ne jamais committer `.env`.**

| Variable | Rôle | Sans elle |
|----------|------|-----------|
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` (Gmail ou Brevo) | e-mails de vérification, invitations, mot de passe oublié | les e-mails s’affichent dans la console |
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL` (Groq / OpenRouter gratuits) | quiz IA, assistant, **tuteur IA, résumés IA** | quiz tirés du texte des ressources, résumés extractifs |
| `OPENAI_VISION_MODEL` (facultatif) | lecture des captures par le tuteur et les résumés | modèle multimodal Groq par défaut |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | événements en ligne (visio) | la visio est indisponible |

---

## Vue d’ensemble commune (tableaux de bord)

En haut des **trois** tableaux de bord, une même bande « Vue d’ensemble » rassemble **toutes les parties
du projet** pour l’utilisateur connecté. Chaque tuile est un chiffre réel (aucune donnée inventée) et
renvoie vers la page où l’on peut agir.

On y accède par l’entrée **« Tableau de bord »**, en tête de la barre latérale des trois espaces.

| Espace | Parties affichées |
|--------|-------------------|
| **Étudiant** `/etudiant/` | *Cours et ressources* (modules suivis, progression moyenne, échéances à 7 jours, certificats, messages) · *Vie étudiante* (mes clubs, mes événements à venir, mes idées, binômes actifs) · *Mon compte* (profil complété, notes non lues) |
| **Enseignant** `/back/` | *Cours et ressources* (modules publiés, classes affectées, rendus à corriger, messages) · *Suivi des étudiants* (mes étudiants, à accompagner, séances de présence ouvertes, annonces 30 j) · *Campus et compte* (événements, profil professionnel, notifications) |
| **Admin** `/console/` | *Utilisateurs et sécurité* (comptes, invitations en attente, inactifs 30 j, connexions du jour, échecs 24 h / comptes verrouillés) · *Cours et ressources* (modules visibles, classes sans enseignant, rendus en attente, **état de la synchronisation**) · *Vie étudiante* (clubs à valider, événements à venir, idées en attente) |

- Code : `courses/overview.py` (données), tag `{% overview "student" %}` (`courses/templatetags/unisphere.py`),
  gabarit `templates/partials/overview/band.html`, style `static/css/overview.css`, script `static/js/overview.js`.
- Charte : une couleur par partie (indigo cours, rose vie étudiante, sarcelle suivi, violet utilisateurs, vert compte),
  pastille d’état (vert = rien à faire, orange = à surveiller, rouge = à traiter), jauges et compteurs animés.
- Accessibilité : animations ≤ 300 ms désactivées si « réduire les animations » est actif, navigation clavier,
  bande repliable (« Réduire » / « Afficher », mémorisé par espace), responsive (2 colonnes sur mobile), thème sombre.

---

## Les parties du projet

### Cours et ressources (module GestionCours)

- **Academic Studio** (`/back/`) : modules rangés en bibliothèque par classe, chapitres imbriqués → ressources dans un même formulaire, quiz générés par IA pour un chapitre précis (brouillon à relire), séries d’exercices et correction, salle de classe 3D (`/back/salle-de-classe/`), messagerie avec les étudiants.
- **Digital Student Desk** (`/etudiant/`) : journée de l’étudiant, livre du module, notes en post-it, progression réelle, résultats, certificats, vestiaire « Mes enseignants » (fiches publiques), messagerie.
- **Academic Control Center** (`/console/`) : salle de contrôle du campus, classes, vestiaire des enseignants (`/console/vestiaire/`), affectation des classes aux enseignants depuis la fiche utilisateur.
- **Barre latérale par grandes parties** (`courses/navigation.py`) : chaque équipe déclare sa partie dans `GROUPS` et ses rubriques dans `NAV` (« Cours et ressources », « Vie étudiante », « Suivi des étudiants », « Utilisateurs », « Sécurité »).

#### Atelier IA (Tuteur IA + Résumés IA)

Accessible aux étudiants et aux enseignants : barre latérale → *Cours et ressources* → **Atelier IA**,
ou depuis un module (« Tuteur IA », « Résumé IA d’un chapitre ») et chaque chapitre du Studio (« Résumé IA »).

- **Tuteur IA** (`/ia/tuteur/`) : répond à n’importe quelle question de cours.
  - Pièces jointes : **capture d’écran** (collée avec Ctrl+V ou glissée), **PDF** (série, TD, polycopié) ou texte.
  - Trois modes : *Expliquer*, *Résoudre pas à pas*, *Me guider (indices)* — ce dernier ne donne pas la solution.
  - Module de référence facultatif : la réponse s’appuie alors sur ses chapitres et ressources.
  - Historique des conversations, formules rendues (KaTeX), code coloré, copie d’une réponse ; 40 questions / heure / compte.
- **Résumés IA** (`/ia/resumes/`) : à partir d’un **chapitre** (ressources du chapitre, y compris le texte des PDF déposés)
  ou d’un **fichier importé** (PDF, capture, texte).
  - Format au choix : **carte mentale** (interactive, repliable, export PNG), **fiche de révision** (sections, notions clés,
    formules, questions d’auto-évaluation), **points clés**, **PDF** (A4, téléchargeable) — on passe ensuite d’un format à l’autre.
  - Longueur : court, standard, détaillé.
  - Enseignant : « **Publier pour la classe** » remplace le résumé officiel du chapitre.
- **Sans clé IA**, rien n’est inventé : le tuteur l’indique (et cherche dans le module si un module est choisi), le résumé est
  *extractif* (uniquement des phrases réellement présentes dans la source).
- Captures : modèle multimodal `OPENAI_VISION_MODEL` (par défaut sur Groq : `meta-llama/llama-4-scout-17b-16e-instruct`).
- PDF : `pypdf` est utilisé s’il est installé (`uv add pypdf`, recommandé) ; sinon un lecteur intégré lit les PDF générés
  numériquement. Un PDF scanné n’a pas de texte : envoyez-en une capture.
- Code : `courses/ai_studio.py` (tuteur, résumés, export PDF), `courses/ai_files.py` (lecture des fichiers),
  `courses/ai_markdown.py`, `courses/ai_views.py`, gabarits `templates/courses/ai/`, `static/js/ai-*.js`, `static/css/ai-studio.css`.
  Les conversations et résumés sont privés (chaque compte ne voit que les siens).

### Gestion des utilisateurs

- **Création de comptes** par l’admin (unitaire ou import en masse), **invitation par e-mail** (le compte est activé quand l’utilisateur choisit son mot de passe), **inscription libre** des étudiants avec vérification d’e-mail (`/inscription/`).
- **Profil** : rôle, classe (`academic_level`), matricule, téléphone, photo, compétences, centres d’intérêt, bio ; pour les enseignants : département, grade, spécialités, bureau, permanences. **Ces informations alimentent directement les fiches** de l’étudiant et de l’enseignant (voir ci-dessous).
- **Groupes** (`/console/groupes/`) : groupes d’une classe pour une année (ex. `3IA-1`), avec étudiants et enseignants référents.
- **Gestion des permissions** : matrice rôle × fonctionnalité modifiable (`courses/permissions.py`, `/console/permissions/`).
- **Profil de compétences automatique**, **analyse du comportement d’apprentissage**, **étudiants à accompagner**, **recommandations personnalisées** et **matching intelligent / binômes** : moteur à règles explicables (`courses/intelligence.py`).
- **Présences** et **annonces** côté enseignant, **assistant** (bulle 💬) sur toutes les pages (`courses/assistant.py`).
- **Recherche et filtrage** des utilisateurs : statut, rôle, classe, compétences, tri.

### Sécurité

- **Historique des connexions** : connexions, échecs (dont comptes désactivés) et déconnexions, avec IP et navigateur ; alerte et **verrouillage temporaire** après des tentatives répétées.
- **Suivi de l’activité** : middleware qui journalise pages consultées et actions (`courses/middleware.py`).
- **Comptes inactifs** : sans connexion depuis N jours, relance ou désactivation groupée.
- **Connexion Face ID** (facultative, `/connexion/camera/`).

### Clubs, événements et idées

- **Clubs** (`/clubs/`) : proposition par un étudiant, validation par l’admin, membres et bureau.
- **Événements** (`/events/`) : création et gestion réservées aux responsables de club, inscriptions, carte, événements en ligne via LiveKit.
- **Boîte à idées** (`/ideas/`) : propositions des utilisateurs, modération par l’admin (`/ideas/admin-panel/`).
- Côté étudiant, clubs et événements sont aussi intégrés au bureau : `/etudiant/?section=clubs` et `/etudiant/?section=events`.

---

## Synchronisation Utilisateurs ↔ Cours

Les comptes sont créés et modifiés par la **gestion des utilisateurs** ; la partie **Cours et ressources** s’aligne
automatiquement, quel que soit l’écran utilisé (création admin, import, inscription, changement de classe, groupes…).
Code : `courses/sync.py` (signaux Django chargés dans `courses/apps.py`).

| Événement côté utilisateurs | Effet côté cours |
|-----------------------------|------------------|
| Un étudiant est créé ou son profil enregistré | il est inscrit **immédiatement** aux modules publiés de **sa** classe |
| Un étudiant change de classe | ses inscriptions aux modules de l’ancienne classe sont retirées, celles de la nouvelle ajoutées ; son historique (quiz, rendus, certificats, documents ouverts) est conservé |
| Un compte devient enseignant ou admin | il ne garde aucune inscription d’étudiant |
| Un enseignant devient référent d’un groupe (ex. `3IA-1`) | la classe du groupe (`3IA`) lui est affectée dans l’Academic Studio |

**Identifiants** : un seul identifiant par personne, le `User` Django (`id`). Le profil (`UserProfile`), les inscriptions,
les modules (`instructor`), les affectations de classes (`TeacherProgramAssignment`) et les groupes pointent tous vers lui.
Le **matricule** (`student_id`) est une donnée du profil, saisie à la création du compte.

**Fiches générées à partir des comptes** :
- fiche **enseignant** (vestiaire admin et « Mes enseignants » côté étudiant) : grade, département, bureau, permanences, spécialités, bio — tels que saisis dans la gestion des utilisateurs ;
- fiche **étudiant** : classe, matricule, compétences et centres d’intérêt déclarés, plus l’activité réelle dans les modules.

**Vérifier / réparer** :

```bash
python manage.py check_sync          # liste les écarts (✓ ou !) — « Tout est synchronisé. » si rien
python manage.py check_sync --fix    # répare ce qui ne demande aucune décision humaine
```

Contrôles effectués : comptes sans profil, étudiants sans classe valide ou sans matricule, enseignants/admins inscrits comme
étudiants, étudiants non inscrits à un module de leur classe ou inscrits dans une autre classe, modules d’un enseignant hors
de ses classes, référents de groupe sans la classe du groupe, étudiants placés dans le groupe d’une autre classe, classes
affectées à un compte non enseignant. Le résultat apparaît aussi dans la tuile **« Synchro comptes ↔ cours »** du tableau de bord admin.

---

## Liens d’accès

| Espace | URL |
|--------|-----|
| Accueil public | http://127.0.0.1:8000/ |
| Connexion | http://127.0.0.1:8000/connexion/ |
| Redirection selon rôle | http://127.0.0.1:8000/espace/ |
| **Inscription étudiant** (choix filière/spécialité) | http://127.0.0.1:8000/inscription/ |
| **Espace étudiant** | http://127.0.0.1:8000/etudiant/ |
| Quiz / résultats étudiant | http://127.0.0.1:8000/etudiant/quiz/ · http://127.0.0.1:8000/etudiant/resultats/ |
| Compétences / recommandations / matching | http://127.0.0.1:8000/etudiant/competences/ · http://127.0.0.1:8000/etudiant/recommandations/ · http://127.0.0.1:8000/etudiant/matching/ |
| Binômes | http://127.0.0.1:8000/etudiant/binomes/ |
| **Tuteur IA · Résumés IA** | http://127.0.0.1:8000/ia/tuteur/ · http://127.0.0.1:8000/ia/resumes/ |
| **Espace enseignant** | http://127.0.0.1:8000/back/ |
| Étudiants / à accompagner (enseignant) | http://127.0.0.1:8000/back/etudiants/ · http://127.0.0.1:8000/back/accompagnement/ |
| Salle de classe 3D | http://127.0.0.1:8000/back/salle-de-classe/ |
| **Console admin** | http://127.0.0.1:8000/console/ |
| Utilisateurs · groupes · permissions | http://127.0.0.1:8000/console/utilisateurs/ · http://127.0.0.1:8000/console/groupes/ · http://127.0.0.1:8000/console/permissions/ |
| Modules · classes · vestiaire (admin) | http://127.0.0.1:8000/console/modules/ · http://127.0.0.1:8000/console/classes/ · http://127.0.0.1:8000/console/vestiaire/ |
| Connexions · activité · inactifs | http://127.0.0.1:8000/console/connexions/ · http://127.0.0.1:8000/console/activite/ · http://127.0.0.1:8000/console/inactifs/ |
| Étudiants à accompagner (admin) | http://127.0.0.1:8000/console/accompagnement/ |
| Clubs · événements · idées | http://127.0.0.1:8000/clubs/ · http://127.0.0.1:8000/events/ · http://127.0.0.1:8000/ideas/ |
| Django Admin | http://127.0.0.1:8000/admin/ |

---

## Comptes démo (id / mot de passe)

> Comptes **de test uniquement** (base locale), créés par `python manage.py seed_demo`.  
> Mot de passe enseignant : **`edu2024`** · Mot de passe étudiant : **`etu2024`**  
> Connexion : http://127.0.0.1:8000/connexion/

### Administrateur

| Identifiant | Mot de passe | Accès |
|-------------|--------------|--------|
| `admin` | `Admin@2024` | Console `/console/` + Django Admin `/admin/` |

### Enseignants (Academic Studio `/back/`)

Un enseignant ne voit que les classes que l’admin lui a affectées (fiche utilisateur → *Teacher Assignment*).

| Identifiant | Mot de passe | Nom | Classes affectées | Cours |
|-------------|--------------|-----|-------------------|-------|
| `enseignant` | `edu2024` | Arwa Ben Salem | 1A, 2A, 3A, 3IA | INF101, PRJ101 (brouillon), INF210, INF310, INF340, IA320 |
| `enseignant2` | `edu2024` | Karim Trabelsi | 1A, 1EM, 1GC, 3EM, 4EM-AIR, 4EM-OGI, 5EM-OGI | EM110, EM130, EM140, EM340, OGI410, OGI420, AIR430, OGI510, OGI520, PFE550 |
| `enseignant3` | `edu2024` | Sami Jlassi | 2A, 3A, 4A-DAS, 4A-FINTECH, 5A-DAS, 5A-FINTECH | INF220, INF320, INF330, FIN410, FIN420, DAS410, DAS430, FIN510, PFE510, DAS510, PFE520 |
| `enseignant4` | `edu2024` | Leila Hammami | 1A, 2A, 3IA, 4A-DAS, 5A-DAS, 5A-FINTECH | ALG101, INF120, INF250, IA310, IA330, IA340, DAS420, FIN520, DAS520 |
| `enseignant5` | `edu2024` | Hela Mejri | 1A, 1EM, 1GC, 2A, 3IA, 4A-ACTUARIAT, 4A-FINTECH, 5A-ACTUARIAT | MAT150, MAT160, MAT250, MAT340, FIN430, ACT410, ACT420, ACT430, ACT510, ACT520, PFE540, MAT111, MAT112 |
| `enseignant6` | `edu2024` | Mohamed Ayari | 1A, 2A, 3A, 4A-SSA, 5A-SSA | SYS110, INF230, INF240, INF350, SSA410, SSA420, SSA430, SSA510, SSA520, PFE530 |
| `enseignant7` | `edu2024` | Rim Chaabane | 1EM, 2EM, 3EM, 4EM-MECAT, 5EM-MECAT | EM120, EM210, EM230, EM310, EM320, MEC410, MEC420, MEC430, MEC510, MEC520, PFE560 |
| `enseignant8` | `edu2024` | Walid Ferchichi | 2EM, 3EM, 4EM-AIR, 4EM-OGI, 5EM-AIR | EM220, EM240, EM330, OGI430, AIR410, AIR420, AIR510, AIR520, PFE570 |
| `enseignant9` | `edu2024` | Nadia Kammoun | 1GC, 2GC, 3GC, 4GC, 5GC | GC110, GC130, GC210, GC310, GC410, GC420, GC510, PFE580 |
| `enseignant10` | `edu2024` | Fares Haddad | 1GC, 2GC, 3GC, 4GC, 5GC | GC120, GC220, GC230, GC320, GC330, GC430, GC520 |
| `enseignant11` | `edu2024` | Salma Dridi | 1A | ANG110 (brouillon) |

### Étudiants (Digital Student Desk `/etudiant/`)

Au moins un étudiant par classe. Les modules publiés de sa classe lui sont affectés automatiquement.

| Identifiant | Mot de passe | Nom | Classe | Modules affectés |
|-------------|--------------|-----|--------|------------------|
| `etudiant1` | `etu2024` | Sara Mansouri | **1A** | 6 |
| `etu_1a_2` | `etu2024` | Mariem Ben Ali | **1A** | 6 |
| `etu_1a_3` | `etu2024` | Hamza Toumi | **1A** | 6 |
| `etudiant2` | `etu2024` | Youssef Gharbi | **2A** | 6 |
| `etu_2a_2` | `etu2024` | Eya Chebbi | **2A** | 6 |
| `etu_3a` | `etu2024` | Rania Saidi | **3A** | 5 |
| `etudiant3` | `etu2024` | Ines Bouaziz | **3IA** | 5 |
| `etu_3ia_2` | `etu2024` | Aziz Ben Amor | **3IA** | 5 |
| `etudiant4` | `etu2024` | Amine Khelifi | **4A-FINTECH** | 3 |
| `etu_4a_das` | `etu2024` | Mehdi Karray | **4A-DAS** | 3 |
| `etu_4a_ssa` | `etu2024` | Yasmine Labidi | **4A-SSA** | 3 |
| `etu_4a_act` | `etu2024` | Skander Mbarek | **4A-ACTUARIAT** | 3 |
| `etu_5a_fin` | `etu2024` | Lina Zouari | **5A-FINTECH** | 3 |
| `etu_5a_das` | `etu2024` | Bilel Hamdi | **5A-DAS** | 3 |
| `etu_5a_ssa` | `etu2024` | Asma Riahi | **5A-SSA** | 3 |
| `etu_5a_act` | `etu2024` | Khalil Masmoudi | **5A-ACTUARIAT** | 3 |
| `etudiant_em` | `etu2024` | Nour Jebali | **1EM** | 5 |
| `etu_2em` | `etu2024` | Ahmed Fourati | **2EM** | 4 |
| `etu_3em` | `etu2024` | Syrine Ghodbane | **3EM** | 4 |
| `etu_4em_ogi` | `etu2024` | Oussama Ben Youssef | **4EM-OGI** | 3 |
| `etu_4em_mecat` | `etu2024` | Fatma Aouadi | **4EM-MECAT** | 3 |
| `etu_4em_air` | `etu2024` | Rayen Tlili | **4EM-AIR** | 3 |
| `etu_5em_ogi` | `etu2024` | Chaima Jaziri | **5EM-OGI** | 3 |
| `etu_5em_mecat` | `etu2024` | Achraf Nasri | **5EM-MECAT** | 3 |
| `etu_5em_air` | `etu2024` | Ons Belhadj | **5EM-AIR** | 3 |
| `etudiant_gc` | `etu2024` | Omar Sassi | **1GC** | 4 |
| `etu_2gc` | `etu2024` | Wassim Kefi | **2GC** | 3 |
| `etu_3gc` | `etu2024` | Malek Sghaier | **3GC** | 3 |
| `etu_4gc` | `etu2024` | Dorra Ellouze | **4GC** | 3 |
| `etu_5gc` | `etu2024` | Iheb Mzoughi | **5GC** | 3 |

### Programme par classe (95 cours · ~400 chapitres)

Chaque cours a 4 à 5 chapitres. Source : `courses/management/commands/_curriculum.py`.

| Classe | Cours |
|--------|-------|
| **1A** | INF101 Programmation Python · ALG101 Algorithmique · INF120 Introduction aux bases de données · MAT150 Algèbre linéaire · MAT160 Analyse · SYS110 Architecture des ordinateurs · ANG110 Anglais technique *(brouillon)* · PRJ101 Projet intégrateur 1A *(brouillon)* |
| **2A** | INF210 Structures de données · INF220 Programmation orientée objet · INF230 Réseaux informatiques · INF240 Systèmes d'exploitation · INF250 Bases de données avancées · MAT250 Probabilités et statistiques |
| **3A** | INF310 Génie logiciel · INF320 Développement web · INF330 Développement mobile · INF340 Méthodes agiles et DevOps · INF350 Sécurité informatique |
| **3IA** | IA310 Fondements de l'intelligence artificielle · IA320 Machine Learning · IA330 Deep Learning · IA340 Traitement automatique du langage · MAT340 Optimisation |
| **4A-FINTECH** | FIN410 Blockchain et Fintech · FIN420 Systèmes de paiement · FIN430 Finance de marché |
| **4A-DAS** | DAS410 Architecture des données · DAS420 Big Data · DAS430 Visualisation de données |
| **4A-SSA** | SSA410 Cryptographie avancée · SSA420 Sécurité des réseaux · SSA430 Tests d'intrusion |
| **4A-ACTUARIAT** | ACT410 Mathématiques actuarielles vie · ACT420 Statistique inférentielle · ACT430 Programmation R pour l'actuariat |
| **5A-FINTECH** | FIN510 RegTech et conformité · FIN520 IA pour la finance · PFE510 Projet de fin d'études — Fintech |
| **5A-DAS** | DAS510 Data engineering dans le cloud · DAS520 MLOps · PFE520 Projet de fin d'études — DAS-info |
| **5A-SSA** | SSA510 Gouvernance de la sécurité · SSA520 Sécurité du cloud et DevSecOps · PFE530 Projet de fin d'études — SSA |
| **5A-ACTUARIAT** | ACT510 Actuariat non-vie · ACT520 Solvabilité II et gestion des risques · PFE540 Projet de fin d'études — Actuariat |
| **1EM** | EM110 Résistance des matériaux · EM120 Électricité générale · EM130 Mécanique générale · MAT111 Mathématiques pour l'ingénieur · EM140 Dessin technique et CAO |
| **2EM** | EM210 Électronique analogique · EM220 Thermodynamique · EM230 Machines électriques · EM240 Mécanique des fluides |
| **3EM** | EM310 Automatique · EM320 Électronique de puissance · EM330 Transferts thermiques · EM340 Fabrication mécanique |
| **4EM-OGI** | OGI410 Organisation et gestion de la production · OGI420 Lean manufacturing · OGI430 Gestion de la maintenance |
| **4EM-MECAT** | MEC410 Systèmes embarqués · MEC420 Robotique · MEC430 Capteurs et actionneurs |
| **4EM-AIR** | AIR410 Aérodynamique · AIR420 Propulsion aéronautique · AIR430 Structures aéronautiques |
| **5EM-OGI** | OGI510 Supply chain management · OGI520 Qualité et Six Sigma · PFE550 Projet de fin d'études — OGI |
| **5EM-MECAT** | MEC510 Industrie 4.0 et systèmes cyber-physiques · MEC520 Vision industrielle · PFE560 Projet de fin d'études — MecaT |
| **5EM-AIR** | AIR510 Maintenance aéronautique · AIR520 Mécanique du vol · PFE570 Projet de fin d'études — Option Air |
| **1GC** | GC110 Matériaux de construction · GC120 Topographie · GC130 Dessin de bâtiment · MAT112 Mathématiques pour l'ingénieur |
| **2GC** | GC210 Résistance des matériaux · GC220 Mécanique des sols · GC230 Hydraulique générale |
| **3GC** | GC310 Béton armé · GC320 Géotechnique et fondations · GC330 Routes et voiries |
| **4GC** | GC410 Calcul des structures · GC420 Construction métallique · GC430 Hydraulique urbaine |
| **5GC** | GC510 Ouvrages d'art · GC520 Management de projet de construction et BIM · PFE580 Projet de fin d'études — Génie civil |

Contenu d’exemple : quelques ressources (liens publics réels : docs Python, Django, scikit-learn, SQLite) et un quiz publié « CC Python n°1 » dans INF101.

**Inscription libre :** http://127.0.0.1:8000/inscription/  
→ choix filière (Info / EM / GC) puis année/spécialité.

### Parcours supportés
- **Info :** 1A, 2A (TC) · 3A, 3IA · 4A/5A Fintech, DAS-info, SSA, Actuariat  
- **EM :** 1EM, 2EM, 3EM · 4A/5A OGI, MecaT, Option Air  
- **GC :** 1GC → 5GC

---

## Règles métier (rôles)

| Action | Étudiant | Enseignant | Admin |
|--------|----------|------------|-------|
| Voir les modules de sa classe | Oui | — | Tous |
| Créer / modifier / supprimer un module | **Non** | Oui (ses modules, dans ses classes) | Oui |
| Gérer ressources, quiz, exercices | **Non** | Oui | Oui |
| Passer un quiz, rendre un exercice | Oui | Non | Non |
| Voir des étudiants | Ses binômes | Ceux de ses classes et groupes | Tous |
| Créer / modifier des comptes, affecter des classes | Non | Non | Oui |
| Proposer un club / une idée | Oui | Oui | Oui |
| Valider clubs et idées | Non | Non | Oui |
| Notifications, messagerie | Oui | Oui | Oui |

L’affectation des modules est **automatique** : `academic_level` de l’étudiant = `level` du module publié (voir *Synchronisation*).
Un enseignant ne voit que les classes que l’admin lui a affectées (ou celles des groupes dont il est référent).

---

## Tests

```bash
python manage.py test courses ClubsApp EventsApp IdeasApp --parallel 1
```

- `courses/tests.py` : gestion des utilisateurs, sécurité, intelligence, binômes, groupes.
- `courses/tests_gestion_cours.py` : cours et ressources, navigation, **synchronisation comptes ↔ cours** (`UserCoursesSyncTests`) **vue d’ensemble** (`OverviewBandTests`) et **Atelier IA** (`AiStudioTests`).
- `ClubsApp/tests.py`, `EventsApp/tests.py` : clubs et événements.

---

## Structure du code

```
edu_platform/          réglages, URLs racine
courses/               cours et ressources + gestion des utilisateurs + sécurité
  models.py            UserProfile, Course, Chapter, Resource, Quiz, Enrollment, StudentGroup, …
  sync.py              synchronisation comptes ↔ cours (signaux + rapport check_sync)
  overview.py          vue d’ensemble commune des tableaux de bord
  ai_studio.py         Atelier IA : tuteur, résumés, export PDF (+ ai_files, ai_markdown, ai_views)
  navigation.py        barre latérale par grandes parties
  intelligence.py      compétences, accompagnement, recommandations, matching
  management/commands/ seed_demo, check_sync
ClubsApp/              clubs (namespace « clubs »)
EventsApp/             événements (namespace « events »)
IdeasApp/              boîte à idées (namespace « ideas »)
templates/             gabarits (layouts par espace, partials partagés)
static/                CSS, JS, icônes (static/img/icons.svg)
```

---

## Recréer les données

```bash
python manage.py seed_demo
python manage.py check_sync
```

`seed_demo` crée aussi un groupe `<classe>-1` par classe pour l’année en cours (étudiants de la classe + enseignants
affectés) et renseigne le département des enseignants quand il se déduit sans ambiguïté de leurs classes
(sans jamais écraser une valeur déjà saisie).
