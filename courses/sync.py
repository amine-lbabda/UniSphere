"""
Synchronisation Utilisateurs ↔ Cours et ressources.

Les comptes sont créés et modifiés par la gestion des utilisateurs (création
par l'admin, import en masse, inscription confirmée par e-mail, changement de
classe, groupes…). Ces signaux gardent la partie pédagogique alignée, quel que
soit l'écran qui a modifié le compte :

* un étudiant est inscrit aux modules publiés de SA classe dès que son profil
  est enregistré (pas seulement à sa première visite) ;
* s'il change de classe, ses inscriptions aux modules de l'ancienne classe sont
  retirées (son historique — quiz, documents ouverts, rendus, certificats —
  est conservé : il ne dépend pas de l'inscription) ;
* un enseignant référent d'un groupe (ex. « 3IA-1 ») reçoit l'affectation de la
  classe correspondante (« 3IA ») dans l'Academic Studio.

`python manage.py check_sync` vérifie l'ensemble (et `--fix` répare).
"""

from django.db.models.signals import m2m_changed, post_save, pre_save
from django.dispatch import receiver

from .models import (
    Course,
    Enrollment,
    StudentGroup,
    TeacherProgramAssignment,
    UserProfile,
    assign_modules_for_student,
)


@receiver(pre_save, sender=UserProfile)
def _remember_previous_class(sender, instance, **kwargs):
    if instance.pk:
        old = UserProfile.objects.filter(pk=instance.pk).values("role", "academic_level").first()
        instance._previous = old or {}
    else:
        instance._previous = {}


def leave_other_classes(user, level):
    """Retire les inscriptions aux modules d'autres classes. Renvoie le nombre retiré."""
    stale = Enrollment.objects.filter(student=user).exclude(course__level=level)
    count = stale.count()
    if count:
        stale.delete()
    return count


@receiver(post_save, sender=UserProfile)
def _sync_student_modules(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    previous = getattr(instance, "_previous", {}) or {}
    if instance.role != UserProfile.Role.STUDENT:
        # Le profil créé par défaut est « étudiant 1A » : quand le compte devient
        # enseignant ou admin, il ne garde aucune inscription d'étudiant.
        if previous.get("role") == UserProfile.Role.STUDENT:
            Enrollment.objects.filter(student=instance.user).delete()
        return
    if not instance.academic_level:
        return
    changed_class = previous.get("academic_level") not in (None, instance.academic_level)
    became_student = previous.get("role") not in (None, UserProfile.Role.STUDENT)
    if changed_class or became_student:
        leave_other_classes(instance.user, instance.academic_level)
    assign_modules_for_student(instance.user)


@receiver(m2m_changed, sender=StudentGroup.teachers.through)
def _group_teachers_get_the_class(sender, instance, action, pk_set, **kwargs):
    """Référent d'un groupe → la classe du groupe lui est affectée (ajout uniquement)."""
    if action != "post_add" or not pk_set:
        return
    groups = [instance] if isinstance(instance, StudentGroup) else list(
        StudentGroup.objects.filter(pk__in=pk_set)
    )
    from django.contrib.auth import get_user_model

    if isinstance(instance, StudentGroup):
        teachers = get_user_model().objects.filter(pk__in=pk_set)
    else:  # ajout depuis l'utilisateur : instance = enseignant
        teachers = [instance]
    for group in groups:
        if not group.program:
            continue
        for teacher in teachers:
            TeacherProgramAssignment.objects.get_or_create(teacher=teacher, program_code=group.program)


# ─── Diagnostic (utilisé par la commande check_sync et les tests) ──────────


def sync_report(fix=False):
    """
    Liste des écarts entre comptes et partie pédagogique.
    Chaque entrée : {"code", "label", "items": [texte…]}. Avec fix=True, répare
    ce qui peut l'être sans décision humaine.
    """
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    from .programs import PROGRAM_LABELS

    User = get_user_model()
    report = []

    def add(code, label, items):
        report.append({"code": code, "label": label, "items": items})

    add("no_profile", "Comptes sans profil", [u.username for u in User.objects.filter(profile__isnull=True)])
    if fix:
        for u in User.objects.filter(profile__isnull=True):
            UserProfile.objects.get_or_create(user=u)

    students = UserProfile.objects.filter(role=UserProfile.Role.STUDENT).select_related("user")
    add("bad_class", "Étudiants sans classe valide",
        [p.user.username for p in students if p.academic_level not in PROGRAM_LABELS])
    add("no_matricule", "Étudiants sans matricule", [p.user.username for p in students if not p.student_id])

    missing, foreign = [], []
    for p in students:
        if p.academic_level not in PROGRAM_LABELS:
            continue
        due = Course.objects.filter(
            status=Course.Status.PUBLISHED, is_visible=True, level=p.academic_level
        ).exclude(enrollments__student=p.user)
        if due.exists():
            missing.append(f"{p.user.username} ({p.academic_level}) : {', '.join(due.values_list('code', flat=True))}")
            if fix:
                assign_modules_for_student(p.user)
        other = Enrollment.objects.filter(student=p.user).exclude(course__level=p.academic_level)
        if other.exists():
            foreign.append(f"{p.user.username} ({p.academic_level}) : {', '.join(other.values_list('course__code', flat=True))}")
            if fix:
                leave_other_classes(p.user, p.academic_level)
    staff_enrolled = Enrollment.objects.exclude(student__profile__role=UserProfile.Role.STUDENT)
    add("staff_enrolled", "Enseignants ou admins inscrits comme étudiants",
        sorted({f"{u} → {c}" for u, c in staff_enrolled.values_list("student__username", "course__code")}))
    if fix:
        staff_enrolled.delete()
    add("missing_enrollment", "Étudiants non inscrits à un module publié de leur classe", missing)
    add("foreign_enrollment", "Étudiants inscrits à un module d'une autre classe", foreign)

    outside = []
    for c in Course.objects.exclude(instructor__isnull=True).select_related("instructor"):
        if c.level and not TeacherProgramAssignment.objects.filter(teacher=c.instructor, program_code=c.level).exists():
            outside.append(f"{c.code} ({c.level}) — {c.instructor.username}")
    add("course_outside_assignment", "Modules d'un enseignant sans affectation à leur classe", outside)

    group_teachers = []
    for g in StudentGroup.objects.prefetch_related("teachers"):
        for t in g.teachers.all():
            if not TeacherProgramAssignment.objects.filter(teacher=t, program_code=g.program).exists():
                group_teachers.append(f"{t.username} référent de {g.name} sans la classe {g.program}")
                if fix:
                    TeacherProgramAssignment.objects.get_or_create(teacher=t, program_code=g.program)
    add("group_teacher_unassigned", "Référents de groupe sans la classe du groupe", group_teachers)

    mixed = []
    for g in StudentGroup.objects.prefetch_related("students__profile"):
        for s in g.students.all():
            level = getattr(getattr(s, "profile", None), "academic_level", "")
            if level != g.program:
                mixed.append(f"{s.username} ({level or '—'}) dans {g.name} ({g.program})")
    add("group_class_mismatch", "Étudiants dans un groupe d'une autre classe (à corriger à la main)", mixed)

    wrong_role = list(
        TeacherProgramAssignment.objects.exclude(
            Q(teacher__profile__role__in=[UserProfile.Role.TEACHER, UserProfile.Role.ADMIN])
            | Q(teacher__is_superuser=True)
        ).values_list("teacher__username", "program_code")
    )
    add("assignment_not_teacher", "Classes affectées à un compte qui n'est pas enseignant",
        [f"{u} → {c}" for u, c in wrong_role])
    return report
