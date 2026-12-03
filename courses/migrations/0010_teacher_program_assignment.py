from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("courses", "0009_resource_scheduling"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeacherProgramAssignment",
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
                    "program_code",
                    models.CharField(
                        choices=[
                            ("1A", "1A — Tronc commun Info"),
                            ("2A", "2A — Tronc commun Info"),
                            ("3A", "3A — Info (continuité tronc commun)"),
                            ("3IA", "3IA — Intelligence Artificielle"),
                            ("4A-FINTECH", "4A — Fintech"),
                            ("4A-DAS", "4A — DAS-info"),
                            ("4A-SSA", "4A — SSA"),
                            ("4A-ACTUARIAT", "4A — Actuariat"),
                            ("5A-FINTECH", "5A — Fintech"),
                            ("5A-DAS", "5A — DAS-info"),
                            ("5A-SSA", "5A — SSA"),
                            ("5A-ACTUARIAT", "5A — Actuariat"),
                            ("1EM", "1EM — Électromécanique"),
                            ("2EM", "2EM — Électromécanique"),
                            ("3EM", "3EM — Électromécanique"),
                            ("4EM-OGI", "4A EM — OGI"),
                            ("4EM-MECAT", "4A EM — MecaT"),
                            ("4EM-AIR", "4A EM — Option Air"),
                            ("5EM-OGI", "5A EM — OGI"),
                            ("5EM-MECAT", "5A EM — MecaT"),
                            ("5EM-AIR", "5A EM — Option Air"),
                            ("1GC", "1GC — Génie Civil"),
                            ("2GC", "2GC — Génie Civil"),
                            ("3GC", "3GC — Génie Civil"),
                            ("4GC", "4GC — Génie Civil"),
                            ("5GC", "5GC — Génie Civil"),
                        ],
                        max_length=30,
                        verbose_name="Classe / parcours",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "teacher",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="program_assignments",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Enseignant",
                    ),
                ),
            ],
            options={
                "verbose_name": "Affectation enseignant–classe",
                "verbose_name_plural": "Affectations enseignant–classe",
                "ordering": ["program_code"],
                "unique_together": {("teacher", "program_code")},
            },
        ),
    ]
