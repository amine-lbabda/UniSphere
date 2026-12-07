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

### Cours et ressources (module GestionCours)

- **Academic Studio** (`/back/`) : modules rangés en bibliothèque par classe, chapitres → ressources dans un même formulaire, quiz générés par IA pour un chapitre précis (brouillon à relire), séries d’exercices et correction, salle de classe 3D (`/back/salle-de-classe/`).
- **Digital Student Desk** (`/etudiant/`) : journée de l’étudiant, livre du module, progression réelle, résultats, certificats, messagerie avec l’enseignant.
- **Academic Control Center** (`/console/`) : salle de contrôle du campus, classes, vestiaire des enseignants (`/console/vestiaire/`), affectation des classes aux enseignants depuis la fiche utilisateur.
- **Barre latérale par grandes parties** (`courses/navigation.py`) : chaque équipe déclare sa partie dans `GROUPS` et ses rubriques dans `NAV` (« Cours et ressources », « Vie étudiante », « Suivi des étudiants », « Utilisateurs », « Sécurité »).
- **IA** : clé compatible OpenAI (Groq gratuit par défaut) dans `.env`, voir `.env.example` ; sans clé, les quiz sont tirés du texte des ressources.

### Clubs et événements

- Les clubs sont accessibles depuis `/clubs/`; les utilisateurs connectés peuvent proposer un club.
- Les événements sont accessibles depuis `/events/`; leur création et leur gestion sont réservées aux responsables de club.
- Les événements en ligne nécessitent un serveur LiveKit. Ajoutez `LIVEKIT_URL`, `LIVEKIT_API_KEY` et `LIVEKIT_API_SECRET` à l'environnement du serveur (ou au fichier `.env` placé à côté de `manage.py`). Ces valeurs ne doivent pas être publiées.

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