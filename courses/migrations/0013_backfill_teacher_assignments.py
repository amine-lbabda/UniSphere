"""
Data migration: make TeacherProgramAssignment the single source of truth.

Until now, a teacher with no assignment implicitly "owned" the classes of the
courses they teach (runtime fallback). That fallback is removed; to keep those
teachers' current access, we turn it into explicit assignments the admin can
see and revoke. Teachers who already have assignments are left untouched.
No schema change.
"""

from django.db import migrations


def backfill(apps, schema_editor):
    Course = apps.get_model("courses", "Course")
    Assignment = apps.get_model("courses", "TeacherProgramAssignment")
    already = set(Assignment.objects.values_list("teacher_id", flat=True).distinct())
    pairs = (
        Course.objects.exclude(level="")
        .exclude(instructor_id__in=already)
        .values_list("instructor_id", "level")
        .distinct()
    )
    for teacher_id, level in pairs:
        Assignment.objects.get_or_create(teacher_id=teacher_id, program_code=level)


class Migration(migrations.Migration):
    dependencies = [
        ("courses", "0012_exercises_practice_llm"),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
