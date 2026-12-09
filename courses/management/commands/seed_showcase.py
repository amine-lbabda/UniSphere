"""
Jeu de démonstration complet, à lancer APRÈS `seed_demo` :

    python manage.py seed_showcase

* camarades supplémentaires en 1A, 2A et 3IA (mot de passe : etu2024) ;
* groupes, projets, tâches, jalons, réunions et contrats d'équipe — chaque
  groupe appartient à UNE classe et ne réunit que des étudiants de cette classe ;
* idées / réclamations, clubs (bureau + membres) et événements à venir ;
* activité d'apprentissage (documents ouverts, quiz réussis ou échoués, rendus)
  qui alimente la progression et les recommandations personnalisées.

Idempotent : un groupe, un club, un événement ou une idée déjà présent (même
nom / titre) n'est pas recréé ; rien n'est supprimé.
"""
from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group as AuthGroup
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from courses.models import (
    Course, ExerciseSeries, ExerciseSubmission, Quiz, QuizAttempt, ResourceView,
    UserProfile, assign_modules_for_student,
)

from .seed_demo import STUDENT_PASSWORD, Command as SeedDemo

EXTRA_STUDENTS = [
    ("etu_1a_4", "Ghassen", "Mabrouk", "1A", "ESP-2024-004"),
    ("etu_1a_5", "Yosra", "Hammouda", "1A", "ESP-2024-005"),
    ("etu_2a_3", "Firas", "Chaari", "2A", "ESP-2023-016"),
    ("etu_2a_4", "Amira", "Bennour", "2A", "ESP-2023-017"),
    ("etu_3ia_3", "Selim", "Jaouadi", "3IA", "ESP-2022-024"),
    ("etu_3ia_4", "Hiba", "Gharsalli", "3IA", "ESP-2022-025"),
]

# (classe, groupe, description, leader, membres, places, projet, description du projet, tâches)
TEAMS = [
    ("1A", "Les Algorithmiciens", "Équipe de 1A autour des algorithmes de recherche et de tri.",
     "etudiant1", ["etu_1a_2", "etu_1a_3"], 4,
     "Mini-moteur de recherche en Python",
     "Indexer un petit corpus de cours et retrouver les documents pertinents (index inversé, tri par score).",
     [("Collecter le corpus de documents", "completed", "medium"),
      ("Construire l’index inversé", "in_progress", "high"),
      ("Classement des résultats (TF-IDF)", "todo", "high"),
      ("Interface en ligne de commande", "review", "medium"),
      ("Rédiger le rapport", "todo", "low")]),
    ("1A", "Python Squad", "Projet ludique pour réviser les bases de Python.",
     "etu_1a_4", ["etu_1a_5"], 4,
     "Jeu éducatif de quiz en Python",
     "Un jeu de questions en console, avec score et niveaux de difficulté.",
     [("Banque de questions", "in_progress", "medium"),
      ("Moteur de jeu et score", "todo", "high"),
      ("Tests unitaires", "todo", "medium")]),
    ("2A", "Data Explorers", "Analyse de données pour la vie du campus.",
     "etudiant2", ["etu_2a_2", "etu_2a_3"], 4,
     "Analyse des emprunts de la bibliothèque",
     "Nettoyage, exploration et visualisation des emprunts pour proposer de nouveaux horaires.",
     [("Nettoyer le jeu de données", "completed", "high"),
      ("Statistiques descriptives", "completed", "medium"),
      ("Visualisations interactives", "in_progress", "medium"),
      ("Recommandations d’horaires", "todo", "high"),
      ("Soutenance", "todo", "urgent")]),
    ("2A", "Web Builders", "Applications web en Django pour les clubs.",
     "etu_2a_4", [], 3,
     "Site vitrine des clubs",
     "Un site responsive qui présente les clubs et leurs événements.",
     [("Maquettes Figma", "in_progress", "medium"),
      ("Modèle de données", "todo", "high")]),
    ("3IA", "Vision IA", "Vision par ordinateur appliquée à l’industrie.",
     "etudiant3", ["etu_3ia_2", "etu_3ia_3"], 4,
     "Détection de défauts par vision",
     "Classifier des images de pièces (conforme / défectueuse) avec un CNN et expliquer les prédictions.",
     [("Préparer et annoter le dataset", "completed", "high"),
      ("Entraîner un CNN de référence", "in_progress", "high"),
      ("Augmentation de données", "review", "medium"),
      ("Explicabilité (Grad-CAM)", "todo", "medium"),
      ("Démonstrateur web", "todo", "low")]),
    ("3IA", "NLP Lab", "Traitement automatique du langage en français.",
     "etu_3ia_4", [], 3,
     "Résumé automatique de cours",
     "Résumer automatiquement des chapitres de cours et évaluer la qualité des résumés.",
     [("État de l’art", "in_progress", "medium")]),
]

IDEAS = [
    ("etudiant1", "suggestion", "Salle de révision ouverte le samedi",
     "Ouvrir une salle de révision le samedi matin pendant les périodes d’examens.", "accepted"),
    ("etu_1a_2", "suggestion", "Fiches de synthèse partagées par module",
     "Permettre aux étudiants de partager des fiches de synthèse validées par l’enseignant.", "pending"),
    ("etudiant2", "reclamation", "Wi-Fi instable au bloc B",
     "La connexion se coupe souvent au bloc B entre 10 h et 12 h, ce qui gêne les TP.", "accepted"),
    ("etu_2a_2", "suggestion", "Tutorat entre promotions",
     "Des étudiants de 3e année accompagnent les 1re année sur la programmation.", "pending"),
    ("etudiant3", "suggestion", "GPU partagés pour les projets d’IA",
     "Mettre à disposition quelques GPU réservables pour les projets de deep learning.", "pending"),
    ("etu_3ia_2", "reclamation", "Projecteur en panne salle C204",
     "Le projecteur de la salle C204 ne s’allume plus depuis deux semaines.", "rejected"),
    ("etudiant4", "suggestion", "Hackathon FinTech inter-écoles",
     "Organiser un hackathon FinTech avec d’autres écoles et des partenaires bancaires.", "accepted"),
    ("etudiant_em", "reclamation", "Matériel d’atelier insuffisant",
     "Il manque des pieds à coulisse dans l’atelier de mécanique pour les séances de TP.", "pending"),
]

# (nom, description ≤ 100 car., domaine, statut, bureau [(user, rôle)], membres)
CLUBS = [
    ("Club Robotique", "Robots, capteurs et compétitions nationales.", "Technologie", "accepted",
     [("etudiant3", "Président"), ("etu_3ia_2", "Trésorier")], ["etudiant1", "etu_1a_3", "etu_2a_3"]),
    ("Club IA & Data", "Ateliers machine learning, Kaggle et conférences.", "Intelligence artificielle", "accepted",
     [("etu_3ia_3", "Présidente"), ("etudiant2", "Secrétaire")], ["etudiant1", "etu_2a_2", "etu_3ia_4"]),
    ("Club Théâtre", "Improvisation, mise en scène et spectacle de fin d’année.", "Culture", "accepted",
     [("etu_1a_2", "Présidente")], ["etu_2a_4", "etudiant_em"]),
    ("Club Entrepreneuriat", "Idées de start-up, pitchs et rencontres avec des fondateurs.", "Business", "pending",
     [("etudiant4", "Fondateur")], []),
]

# (titre, club, description, J+début, durée (j), type, participants)
EVENTS = [
    ("Atelier Arduino pour débutants", "Club Robotique",
     "Découverte d’Arduino : capteurs, moteurs et premier robot suiveur de ligne.", 5, 0, "onsite",
     ["etudiant1", "etu_1a_3", "etu_2a_3"]),
    ("Hackathon IA — 24 h", "Club IA & Data",
     "24 heures pour résoudre un problème réel avec des données ouvertes.", 12, 1, "onsite",
     ["etudiant2", "etudiant3", "etu_3ia_2", "etu_2a_2"]),
    ("Conférence : l’IA générative en éducation", "Club IA & Data",
     "Conférence en ligne suivie d’un débat sur les usages responsables.", 8, 0, "online",
     ["etudiant1", "etu_1a_2", "etu_3ia_4"]),
    ("Soirée d’improvisation", "Club Théâtre",
     "Matchs d’improvisation ouverts à tous, sans inscription préalable au club.", 18, 0, "onsite",
     ["etu_2a_4", "etudiant_em"]),
]

# Activité d'apprentissage : (étudiant, code module, documents ouverts (nombre), {quiz: bonnes réponses})
LEARNING = [
    ("etudiant1", "INF101", 4, {"CC Python n°1": "all", "CC Python n°2 — Collections": 1}),
    ("etudiant1", "ALG101", 1, {"QCM — Tris et complexité": "all"}),
    ("etudiant1", "INF120", 1, {}),
    ("etu_1a_2", "INF101", 5, {"CC Python n°1": "all", "CC Python n°2 — Collections": "all"}),
    ("etu_1a_2", "MAT150", 1, {"Interrogation — Matrices": 1}),
    ("etu_1a_3", "INF101", 2, {"CC Python n°1": 1}),
    ("etudiant2", "INF210", 1, {"QCM — Structures linéaires et arbres": "all"}),
    ("etudiant2", "INF220", 0, {}),
    ("etu_2a_2", "INF220", 1, {"QCM — Programmation orientée objet": 1}),
    ("etudiant3", "IA320", 2, {"QCM — Apprentissage supervisé": "all"}),
    ("etudiant3", "IA330", 1, {"QCM — Réseaux de neurones": 1}),
    ("etu_3ia_2", "IA320", 1, {}),
]

CAMPUS = (36.8992, 10.1897)  # Esprit, Ariana


class Command(BaseCommand):
    help = "Données de démonstration complètes (équipes par classe, idées, clubs, événements, activité)."

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        self.today = timezone.localdate()
        self.monday = self.today - timedelta(days=self.today.weekday())

        self.stdout.write("Camarades de classe supplémentaires…")
        students_g, _ = AuthGroup.objects.get_or_create(name="Etudiants")
        seeder = SeedDemo(stdout=self.stdout)
        for username, first, last, level, matricule in EXTRA_STUDENTS:
            user = seeder.upsert_user(username, STUDENT_PASSWORD, first, last,
                                      role=UserProfile.Role.STUDENT, program=level,
                                      student_id=matricule, groups=[students_g])
            assign_modules_for_student(user)
        self.users = {u.username: u for u in User.objects.all()}

        self.stdout.write("Équipes, projets et réunions (un niveau par groupe)…")
        for spec in TEAMS:
            self.seed_team(*spec)

        self.stdout.write("Idées et réclamations…")
        self.seed_ideas()
        self.stdout.write("Clubs et événements…")
        self.seed_clubs_and_events()
        self.stdout.write("Activité d’apprentissage…")
        self.seed_learning()
        self.stdout.write(self.style.SUCCESS("Démonstration prête."))

    # ------------------------------------------------------------------ équipes
    def seed_team(self, level, name, description, leader, members, places, ptitle, pdesc, tasks):
        from collaboration.models import (
            ContractAcceptance, Discussion, Group, GroupMember, Meeting, MeetingAttendance,
            Project, ProjectMember, ProjectMilestone, ProjectRole, Task, TaskAssignment, TeamContract,
        )
        if Group.objects.filter(name=name).exists():
            self.stdout.write(f"  · {name} existe déjà")
            return
        lead = self.users[leader]
        team = [lead] + [self.users[u] for u in members]
        for u in team:
            assert u.profile.academic_level == level, f"{u} n’est pas en {level}"
        status = "full" if len(team) >= places else "open"
        group = Group.objects.create(name=name, description=description, created_by=lead,
                                     max_members=places, status=status, academic_level=level)
        gms = [GroupMember.objects.create(group=group, user=u, role="leader" if u == lead else "member",
                                          status="active") for u in team]
        contract = TeamContract.objects.create(
            group=group,
            rules="Réunion chaque lundi ; prévenir 24 h avant une absence ; code relu avant fusion.",
            objectives=f"Livrer « {ptitle} » dans les délais avec une contribution équilibrée.",
        )
        for gm in gms:
            ContractAcceptance.objects.create(contract=contract, member=gm, accepted=True, accepted_at=timezone.now())

        project = Project.objects.create(group=group, title=ptitle, description=pdesc,
                                         start_date=self.monday - timedelta(days=14),
                                         deadline=self.monday + timedelta(days=42), status="in_progress")
        chef = ProjectRole.objects.create(project=project, name="Chef de projet")
        dev = ProjectRole.objects.create(project=project, name="Développeur")
        pms = [ProjectMember.objects.create(project=project, group_member=gm, role=chef if gm.user == lead else dev)
               for gm in gms]

        for i, (title, st, prio) in enumerate(tasks):
            start = self.monday - timedelta(days=7) + timedelta(days=2 * i)
            task = Task.objects.create(
                project=project, title=title, status=st, priority=prio, created_by=lead,
                description=f"Tâche du projet « {ptitle} ».",
                start_date=start, deadline=start + timedelta(days=6 + i),
                estimated_hours=Decimal(4 + 2 * i),
            )
            TaskAssignment.objects.create(task=task, project_member=pms[i % len(pms)])

        ProjectMilestone.objects.create(project=project, title="Cahier des charges validé",
                                        start_date=self.monday - timedelta(days=14),
                                        due_date=self.monday - timedelta(days=3), status="completed")
        ProjectMilestone.objects.create(project=project, title="Prototype fonctionnel",
                                        start_date=self.monday, due_date=self.monday + timedelta(days=11),
                                        status="in_progress")
        ProjectMilestone.objects.create(project=project, title="Soutenance finale",
                                        start_date=self.monday + timedelta(days=30),
                                        due_date=self.monday + timedelta(days=42))

        slots = [(0, time(10, 0), time(11, 0), "Point d’avancement", "Salle B12", ""),
                 (3, time(14, 0), time(15, 30), "Revue de sprint", "", "https://meet.jit.si/unisphere-" + str(group.pk)),
                 (7, time(10, 0), time(11, 0), "Point d’avancement", "Salle B12", "")]
        for d, start, end, title, place, link in slots:
            meeting = Meeting.objects.create(project=project, title=title, date=self.monday + timedelta(days=d),
                                             start_time=start, end_time=end, organizer=lead,
                                             location=place, meeting_link=link,
                                             agenda="1. Avancement des tâches\n2. Blocages\n3. Prochaines étapes")
            for gm in gms:
                MeetingAttendance.objects.create(meeting=meeting, group_member=gm,
                                                 status="accepted" if gm.user == lead else "pending")

        Discussion.objects.create(group=group, author=lead,
                                  body=f"Bienvenue dans {name} ! Le planning du projet est dans le calendrier d’équipe.")
        self.stdout.write(f"  · {name} [{level}] : {len(team)} membres, {len(tasks)} tâches")

    # ------------------------------------------------------------------ idées
    def seed_ideas(self):
        from IdeasApp.models import Idea
        for username, kind, title, content, status in IDEAS:
            if Idea.objects.filter(title=title).exists():
                continue
            Idea.objects.create(author=self.users[username], type=kind, title=title, content=content, status=status)
        self.stdout.write(f"  · {Idea.objects.count()} idées")

    # ------------------------------------------------------------------ clubs
    def seed_clubs_and_events(self):
        from ClubsApp.models import ClubMembership, Clubs, ClubsMembersBoard
        from EventsApp.models import Evenements
        clubs = {}
        for name, desc, field, status, board, members in CLUBS:
            club = Clubs.objects.filter(name=name).first()
            if not club:
                club = Clubs.objects.create(name=name, description=desc, field_club=field, status=status,
                                            accepted=status == "accepted", free_club=True, membership_fee=0)
                for username, role in board:
                    ClubsMembersBoard.objects.create(club=club, member=self.users[username], board_role=role)
                for username in [u for u, _ in board] + members:
                    ClubMembership.objects.get_or_create(club=club, member=self.users[username])
            clubs[name] = club
        for title, club, desc, offset, length, kind, people in EVENTS:
            if Evenements.objects.filter(title=title).exists():
                continue
            start = self.today + timedelta(days=offset)
            event = Evenements.objects.create(
                club=clubs[club], title=title, description=desc, start_date=start,
                end_date=start + timedelta(days=length), type_evenement=kind,
                latitude=CAMPUS[0], longitude=CAMPUS[1], nbr_participants=60,
                online_link="https://meet.jit.si/unisphere-conference-ia" if kind == "online" else None,
            )
            event.participants.set([self.users[u] for u in people])
        self.stdout.write(f"  · {Clubs.objects.count()} clubs, {Evenements.objects.count()} événements")

    # ------------------------------------------------------------------ apprentissage
    def seed_learning(self):
        from courses.views import _student_visible_resources
        n_views = n_attempts = 0
        for username, code, n_docs, quizzes in LEARNING:
            user = self.users[username]
            course = Course.objects.filter(code=code, level=user.profile.academic_level).first()
            if not course:
                continue
            for res in _student_visible_resources(course, user.profile.academic_level)[:n_docs]:
                _, created = ResourceView.objects.get_or_create(student=user, resource=res)
                n_views += created
            for title, good in quizzes.items():
                quiz = Quiz.objects.filter(course=course, title=title).first()
                if not quiz or QuizAttempt.objects.filter(student=user, quiz=quiz).exists():
                    continue
                questions = list(quiz.questions.all())
                total = sum(q.points for q in questions) or 1
                earned, answers = 0, {}
                for i, q in enumerate(questions):
                    right = q.choices.filter(is_correct=True).first()
                    wrong = q.choices.filter(is_correct=False).first()
                    pick = right if (good == "all" or i < good) else (wrong or right)
                    answers[str(q.pk)] = str(pick.pk) if pick else None
                    if pick and pick.is_correct:
                        earned += q.points
                score = round(earned * 100 / total, 1)
                QuizAttempt.objects.create(quiz=quiz, student=user, score=score,
                                           passed=score >= quiz.passing_score, answers=answers)
                n_attempts += 1
            # Série d'exercices rendue quand l'étudiant a bien avancé dans le module.
            if n_docs >= 4:
                for series in ExerciseSeries.objects.filter(course=course, is_published=True):
                    ExerciseSubmission.objects.get_or_create(
                        series=series, student=user,
                        defaults={"text_answer": "Réponses détaillées en pièce jointe.",
                                  "status": ExerciseSubmission.Status.SUBMITTED},
                    )
        self.stdout.write(f"  · {n_views} documents ouverts, {n_attempts} tentatives de quiz")
