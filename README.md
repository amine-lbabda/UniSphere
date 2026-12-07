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

```
UniSphere
├─ .python-version
├─ ClubsApp
│  ├─ admin.py
│  ├─ apps.py
│  ├─ forms.py
│  ├─ migrations
│  │  ├─ 0001_initial.py
│  │  ├─ 0002_clubs_field_club_clubs_free_club_and_more.py
│  │  ├─ 0003_clubs_accepted.py
│  │  ├─ 0004_clubs_status.py
│  │  ├─ 0005_clubs_reasons_not_accepted_alter_clubs_status.py
│  │  ├─ 0006_clubs_appealing_owner_clubs_comments.py
│  │  ├─ 0007_clubmembership.py
│  │  └─ __init__.py
│  ├─ models.py
│  ├─ querysets.py
│  ├─ tests.py
│  ├─ urls.py
│  ├─ views.py
│  └─ __init__.py
├─ courses
│  ├─ admin.py
│  ├─ admin_activities.py
│  ├─ admin_center.py
│  ├─ admin_tools.py
│  ├─ admin_views.py
│  ├─ analytics_views.py
│  ├─ apps.py
│  ├─ assistant.py
│  ├─ auth_views.py
│  ├─ backends.py
│  ├─ builder_views.py
│  ├─ context_processors.py
│  ├─ data_export.py
│  ├─ face.py
│  ├─ forms.py
│  ├─ intelligence.py
│  ├─ library_views.py
│  ├─ management
│  │  ├─ commands
│  │  │  ├─ seed_demo.py
│  │  │  ├─ test_email.py
│  │  │  └─ __init__.py
│  │  └─ __init__.py
│  ├─ middleware.py
│  ├─ migrations
│  │  ├─ 0001_initial.py
│  │  ├─ 0002_alter_course_level_userprofile.py
│  │  ├─ 0003_academic_programs.py
│  │  ├─ 0004_resource_target_level.py
│  │  ├─ 0005_prerequisites_text_and_admin_crud.py
│  │  ├─ 0006_userprofile_phone_photo.py
│  │  ├─ 0007_course_resource_visibility.py
│  │  ├─ 0008_course_chapters_builder.py
│  │  ├─ 0009_resource_scheduling.py
│  │  ├─ 0010_user_management_features.py
│  │  ├─ 0011_face_login.py
│  │  ├─ 0012_gender_email_verification.py
│  │  ├─ 0013_pending_registration.py
│  │  ├─ 0014_study_pairs.py
│  │  ├─ 0015_user_preferences.py
│  │  ├─ 0016_security_accessibility_absence.py
│  │  ├─ 0017_remove_qr_login.py
│  │  ├─ 0018_remove_two_factor.py
│  │  ├─ 0019_teacher_space.py
│  │  ├─ 0020_teacher_preferences.py
│  │  ├─ 0021_admin_center.py
│  │  ├─ 0022_admin_preferences.py
│  │  └─ __init__.py
│  ├─ models.py
│  ├─ pair_views.py
│  ├─ permissions.py
│  ├─ programs.py
│  ├─ roles.py
│  ├─ security.py
│  ├─ security_views.py
│  ├─ settings_views.py
│  ├─ signals.py
│  ├─ teacher_views.py
│  ├─ tests.py
│  ├─ urls.py
│  ├─ users_views.py
│  ├─ views.py
│  └─ __init__.py
├─ edu_platform
│  ├─ asgi.py
│  ├─ settings.py
│  ├─ urls.py
│  ├─ wsgi.py
│  └─ __init__.py
├─ EventsApp
│  ├─ admin.py
│  ├─ apps.py
│  ├─ forms.py
│  ├─ migrations
│  │  ├─ 0001_initial.py
│  │  ├─ 0002_initial.py
│  │  ├─ 0003_evenements_type_evenement.py
│  │  ├─ 0004_remove_clubsmembersboard_club_and_more.py
│  │  ├─ 0005_alter_evenements_fields.py
│  │  ├─ 0006_remove_evenements_participants_and_more.py
│  │  ├─ 0007_evenements_latitude_evenements_longitude_and_more.py
│  │  ├─ 0008_evenements_limit_participants_online_and_more.py
│  │  ├─ 0009_rename_limit_participants_online_evenements_nbr_participants.py
│  │  ├─ 0010_discussions.py
│  │  ├─ 0011_evenements_club.py
│  │  ├─ 0012_alter_evenements_online_link.py
│  │  └─ __init__.py
│  ├─ models.py
│  ├─ querysets.py
│  ├─ services.py
│  ├─ tests.py
│  ├─ urls.py
│  ├─ views.py
│  └─ __init__.py
├─ IdeasApp
│  ├─ admin.py
│  ├─ ai_services.py
│  ├─ apps.py
│  ├─ emails.py
│  ├─ forms.py
│  ├─ migrations
│  │  ├─ 0001_initial.py
│  │  └─ __init__.py
│  ├─ models.py
│  ├─ templates
│  │  └─ IdeasApp
│  │     ├─ admin_idea_list.html
│  │     ├─ base.html
│  │     ├─ idea_confirm_delete.html
│  │     ├─ idea_detail.html
│  │     ├─ idea_form.html
│  │     └─ idea_list.html
│  ├─ tests.py
│  ├─ urls.py
│  ├─ views.py
│  └─ __init__.py
├─ manage.py
├─ pyproject.toml
├─ README.md
├─ requirements.txt
├─ static
│  ├─ css
│  │  ├─ academic-desk.css
│  │  ├─ academic-studio.css
│  │  ├─ admin-studio.css
│  │  ├─ animations.css
│  │  ├─ app.css
│  │  ├─ auth.css
│  │  ├─ book.css
│  │  ├─ course-builder.css
│  │  ├─ courses.css
│  │  ├─ events-clubs.css
│  │  ├─ layout.css
│  │  ├─ main.css
│  │  ├─ pair-space.css
│  │  ├─ preferences.css
│  │  ├─ preview-student.css
│  │  ├─ resources.css
│  │  ├─ student-card.css
│  │  ├─ studio-analytics.css
│  │  ├─ studio-courses.css
│  │  ├─ studio-polish.css
│  │  ├─ studio-quizzes.css
│  │  ├─ studio-resources.css
│  │  ├─ teacher-lms.css
│  │  ├─ teacher-space.css
│  │  ├─ themes.css
│  │  └─ users-plus.css
│  ├─ img
│  │  └─ logo-unisphere.png
│  └─ js
│     ├─ academic-desk.js
│     ├─ academic-studio.js
│     ├─ assistant.js
│     ├─ book.js
│     ├─ charts.js
│     ├─ course-builder.js
│     ├─ desk.js
│     ├─ event_map.js
│     ├─ face-auth.js
│     ├─ interactions.js
│     ├─ livekit_meeting.js
│     ├─ main.js
│     ├─ pair-space.js
│     ├─ settings.js
│     ├─ teacher-lms.js
│     ├─ theme.js
│     ├─ transitions.js
│     └─ tts.js
├─ templates
│  ├─ base.html
│  ├─ base_back.html
│  ├─ clubs
│  │  ├─ confirm_delete.html
│  │  ├─ form.html
│  │  └─ list.html
│  ├─ courses
│  │  ├─ admin
│  │  │  ├─ absences.html
│  │  │  ├─ activity_club_form.html
│  │  │  ├─ activity_discussion_form.html
│  │  │  ├─ activity_event_form.html
│  │  │  ├─ audit_log.html
│  │  │  ├─ categories.html
│  │  │  ├─ clubs.html
│  │  │  ├─ courses.html
│  │  │  ├─ course_form.html
│  │  │  ├─ dashboard.html
│  │  │  ├─ discussions.html
│  │  │  ├─ enrollments.html
│  │  │  ├─ events.html
│  │  │  ├─ groups.html
│  │  │  ├─ group_detail.html
│  │  │  ├─ inactive_users.html
│  │  │  ├─ login_history.html
│  │  │  ├─ notifications.html
│  │  │  ├─ partials
│  │  │  │  └─ pagination.html
│  │  │  ├─ permissions.html
│  │  │  ├─ privacy.html
│  │  │  ├─ question_form.html
│  │  │  ├─ quizzes.html
│  │  │  ├─ quiz_detail.html
│  │  │  ├─ quiz_form.html
│  │  │  ├─ resources.html
│  │  │  ├─ resource_form.html
│  │  │  ├─ security_center.html
│  │  │  ├─ support.html
│  │  │  ├─ teachers.html
│  │  │  ├─ users.html
│  │  │  ├─ users_import.html
│  │  │  ├─ user_detail.html
│  │  │  └─ user_form.html
│  │  ├─ back
│  │  │  ├─ course_analytics.html
│  │  │  ├─ course_builder.html
│  │  │  ├─ course_detail.html
│  │  │  ├─ course_form.html
│  │  │  ├─ course_list.html
│  │  │  ├─ dashboard.html
│  │  │  ├─ question_form.html
│  │  │  ├─ quizzes.html
│  │  │  ├─ quiz_detail.html
│  │  │  ├─ quiz_form.html
│  │  │  ├─ resource_form.html
│  │  │  ├─ resource_library.html
│  │  │  ├─ resource_preview.html
│  │  │  └─ students.html
│  │  ├─ front
│  │  │  ├─ catalog.html
│  │  │  ├─ detail.html
│  │  │  ├─ face_enroll.html
│  │  │  ├─ home.html
│  │  │  ├─ notifications.html
│  │  │  ├─ profile.html
│  │  │  ├─ profile_edit.html
│  │  │  ├─ quiz_result.html
│  │  │  ├─ quiz_take.html
│  │  │  └─ settings.html
│  │  ├─ partials
│  │  │  └─ resource_visual_row.html
│  │  ├─ shared
│  │  │  └─ notifications.html
│  │  ├─ student
│  │  │  ├─ card.html
│  │  │  ├─ card_verify.html
│  │  │  ├─ catalog.html
│  │  │  ├─ charts.html
│  │  │  ├─ club_section.html
│  │  │  ├─ dashboard.html
│  │  │  ├─ events_section.html
│  │  │  ├─ matching.html
│  │  │  ├─ pairs.html
│  │  │  ├─ pair_space.html
│  │  │  ├─ quizzes.html
│  │  │  ├─ resources.html
│  │  │  └─ results.html
│  │  └─ teacher
│  │     ├─ announcements.html
│  │     ├─ attendance_detail.html
│  │     ├─ attendance_list.html
│  │     ├─ stats.html
│  │     ├─ students.html
│  │     └─ student_detail.html
│  ├─ Events
│  │  ├─ confirm_delete.html
│  │  ├─ discussion.html
│  │  ├─ discussion_confirm_delete.html
│  │  ├─ discussion_form.html
│  │  ├─ form.html
│  │  ├─ list.html
│  │  ├─ meeting.html
│  │  └─ partials
│  │     └─ upcoming_events.html
│  ├─ layouts
│  │  ├─ admin.html
│  │  ├─ app_shell.html
│  │  ├─ preview_student.html
│  │  ├─ student.html
│  │  └─ teacher.html
│  └─ registration
│     ├─ account_activate.html
│     ├─ account_invitation_email.html
│     ├─ account_invitation_email.txt
│     ├─ auth_base.html
│     ├─ face_login.html
│     ├─ login.html
│     ├─ login_alert_email.html
│     ├─ login_alert_email.txt
│     ├─ login_alert_review.html
│     ├─ password_reset_complete.html
│     ├─ password_reset_confirm.html
│     ├─ password_reset_done.html
│     ├─ password_reset_email.html
│     ├─ password_reset_email.txt
│     ├─ password_reset_form.html
│     ├─ password_reset_subject.txt
│     ├─ resend_verification.html
│     ├─ signup.html
│     ├─ verification_invalid.html
│     ├─ verification_sent.html
│     ├─ verify_email.html
│     ├─ verify_email.txt
│     └─ _phone_problem.html
└─ uv.lock

```