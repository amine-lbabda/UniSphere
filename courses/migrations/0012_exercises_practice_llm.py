from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("courses", "0011_advanced_features_certs_prereqs_summaries"),
    ]

    operations = [
        migrations.AddField(
            model_name="quiz",
            name="created_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="created_quizzes",
                to=settings.AUTH_USER_MODEL,
                verbose_name="Créé par",
            ),
        ),
        migrations.AddField(
            model_name="quiz",
            name="generation_source",
            field=models.CharField(
                blank=True,
                default="",
                help_text="llm | heuristic | manual",
                max_length=20,
                verbose_name="Source de génération",
            ),
        ),
        migrations.AddField(
            model_name="quiz",
            name="is_practice",
            field=models.BooleanField(
                default=False,
                help_text="N’entre pas dans la note / progression officielle du module.",
                verbose_name="Quiz d’entraînement",
            ),
        ),
        migrations.CreateModel(
            name="ExerciseSeries",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("title", models.CharField(max_length=200, verbose_name="Titre")),
                (
                    "instructions",
                    models.TextField(
                        blank=True,
                        help_text="Consignes pour toute la série (format de rendu, critères, etc.).",
                        verbose_name="Consignes générales",
                    ),
                ),
                (
                    "max_score",
                    models.PositiveIntegerField(default=20, verbose_name="Note maximale"),
                ),
                (
                    "is_published",
                    models.BooleanField(
                        default=False, verbose_name="Publiée aux étudiants"
                    ),
                ),
                (
                    "generated_by_ai",
                    models.BooleanField(default=False, verbose_name="Générée par IA"),
                ),
                (
                    "generation_source",
                    models.CharField(
                        blank=True, default="", max_length=20, verbose_name="Source"
                    ),
                ),
                (
                    "due_date",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="Échéance"
                    ),
                ),
                ("order", models.PositiveIntegerField(default=0, verbose_name="Ordre")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "chapter",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="exercise_series",
                        to="courses.coursechapter",
                        verbose_name="Chapitre",
                    ),
                ),
                (
                    "course",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="exercise_series",
                        to="courses.course",
                        verbose_name="Module",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_exercise_series",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Série d’exercices",
                "verbose_name_plural": "Séries d’exercices",
                "ordering": ["order", "id"],
            },
        ),
        migrations.CreateModel(
            name="ExerciseItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("title", models.CharField(max_length=200, verbose_name="Titre")),
                ("prompt", models.TextField(verbose_name="Énoncé")),
                (
                    "hints",
                    models.TextField(blank=True, verbose_name="Indices / conseils"),
                ),
                (
                    "max_points",
                    models.PositiveIntegerField(default=5, verbose_name="Points"),
                ),
                ("order", models.PositiveIntegerField(default=0, verbose_name="Ordre")),
                (
                    "series",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="items",
                        to="courses.exerciseseries",
                        verbose_name="Série",
                    ),
                ),
            ],
            options={
                "verbose_name": "Exercice",
                "verbose_name_plural": "Exercices",
                "ordering": ["order", "id"],
            },
        ),
        migrations.CreateModel(
            name="ExerciseSubmission",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "text_answer",
                    models.TextField(blank=True, verbose_name="Réponse écrite"),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("draft", "Brouillon"),
                            ("submitted", "Soumis"),
                            ("graded", "Corrigé"),
                            ("returned", "À retravailler"),
                        ],
                        default="draft",
                        max_length=20,
                        verbose_name="Statut",
                    ),
                ),
                (
                    "score",
                    models.FloatField(blank=True, null=True, verbose_name="Note"),
                ),
                (
                    "teacher_feedback",
                    models.TextField(
                        blank=True, verbose_name="Remarques de l’enseignant"
                    ),
                ),
                (
                    "submitted_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="Soumis le"
                    ),
                ),
                (
                    "graded_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="Corrigé le"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "graded_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="graded_exercise_submissions",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Corrigé par",
                    ),
                ),
                (
                    "series",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="submissions",
                        to="courses.exerciseseries",
                        verbose_name="Série",
                    ),
                ),
                (
                    "student",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="exercise_submissions",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Étudiant",
                    ),
                ),
            ],
            options={
                "verbose_name": "Rendu d’exercices",
                "verbose_name_plural": "Rendus d’exercices",
                "ordering": ["-updated_at"],
                "unique_together": {("series", "student")},
            },
        ),
        migrations.CreateModel(
            name="ExerciseSubmissionFile",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "file",
                    models.FileField(
                        upload_to="exercise_submissions/%Y/%m/", verbose_name="Fichier"
                    ),
                ),
                (
                    "original_name",
                    models.CharField(
                        blank=True, max_length=255, verbose_name="Nom original"
                    ),
                ),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "submission",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="files",
                        to="courses.exercisesubmission",
                        verbose_name="Rendu",
                    ),
                ),
            ],
            options={
                "verbose_name": "Fichier de rendu",
                "verbose_name_plural": "Fichiers de rendu",
                "ordering": ["uploaded_at"],
            },
        ),
    ]
