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

---

## Comptes démo (id / mot de passe)

> Mot de passe enseignant : **`edu2024`** · Mot de passe étudiant : **`etu2024`**

### Administrateur

| Identifiant | Mot de passe | Accès |
|-------------|--------------|--------|
| `admin` | `Admin@2024` | Console `/console/` + Django Admin `/admin/` |

### Enseignants (Academic Studio `/back/`)

| Identifiant | Mot de passe | Classes affectées | Exemples de modules |
|-------------|--------------|-------------------|---------------------|
| `enseignant` | `edu2024` | **1A, 2A, 3A, 3IA** | INF101, INF210, INF310, IA320, PRJ101 (brouillon) |
| `enseignant2` | `edu2024` | **1A, 1EM, 4EM-OGI, 1GC** | MAT150, EM110, OGI410, GC110, ANG110 (brouillon) |
| `enseignant3` | `edu2024` | **2A, 3A, 4A-DAS, 4A-FINTECH** | INF220, INF320, DAS410, FIN410 |
| `enseignant4` | `edu2024` | **1A, 2A, 3IA** | INF120, INF230, IA330 |

### Étudiants (parcours différents)

| Identifiant | Mot de passe | Parcours | Ex. modules affectés |
|-------------|--------------|----------|----------------------|
| `etudiant1` | `etu2024` | **1A** (TC Info) | INF101, INF120, MAT150 |
| `etudiant2` | `etu2024` | **2A** (TC Info) | INF210, INF220, INF230 |
| `etudiant3` | `etu2024` | **3IA** | IA320, IA330 |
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
