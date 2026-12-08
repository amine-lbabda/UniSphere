"""
Classes de l'année universitaire (ex. 3IA1 … 3IA6), gérées par l'administration.

- L'admin choisit un parcours et un nombre de classes : les classes
  « <parcours><n> » sont créées pour l'année en cours et les étudiants sont
  répartis équitablement (ordre alphabétique, classe la moins remplie d'abord).
- Ensuite, chaque étudiant inscrit ou qui change de parcours est affecté
  automatiquement à la classe la moins remplie de son parcours.
"""

import re

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import StudentGroup, UserProfile

DEFAULT_CLASS_COUNT = 6


def class_name(program, index):
    return f"{program}{index}"


def _class_re(program):
    return re.compile(rf"^{re.escape(program)}-?(\d+)$", re.I)


def program_classes(program, year=None):
    """Classes numérotées du parcours pour l'année (3IA1, 3IA2…), dans l'ordre."""
    year = year or StudentGroup.current_year()
    rx = _class_re(program)
    groups = [
        g for g in StudentGroup.objects.filter(academic_year=year, program=program)
        if rx.match(g.name)
    ]
    return sorted(groups, key=lambda g: int(rx.match(g.name).group(1)))


def _students(program):
    return (
        get_user_model().objects.filter(
            is_active=True,
            profile__role=UserProfile.Role.STUDENT,
            profile__academic_level=program,
        )
        .order_by("last_name", "first_name", "username")
    )


def distribute(program, count=DEFAULT_CLASS_COUNT, year=None, reset=False):
    """Crée les classes <parcours>1..<count> et y répartit les étudiants.

    reset=False : seuls les étudiants sans classe cette année sont placés.
    reset=True  : toute la répartition du parcours est refaite.
    Retourne (nombre d'étudiants placés, liste des classes).
    """
    year = year or StudentGroup.current_year()
    count = max(1, min(12, int(count)))
    existing = {int(_class_re(program).match(g.name).group(1)): g for g in program_classes(program, year)}
    classes = []
    for i in range(1, count + 1):
        name = class_name(program, i)
        g = existing.get(i)
        if g is None:
            g, _ = StudentGroup.objects.get_or_create(
                name=name, academic_year=year, defaults={"program": program}
            )
        elif g.name != name and not StudentGroup.objects.filter(name=name, academic_year=year).exists():
            g.name = name            # ancien format « 3IA-1 » → « 3IA1 »
            g.save(update_fields=["name"])
        classes.append(g)
    # Ancien groupe couvrant tout le parcours (nommé « 3IA ») : ce n'est pas une
    # classe. Ses enseignants référents sont rattachés aux classes, ses étudiants
    # sont répartis ci-dessous, puis il est supprimé.
    legacy = StudentGroup.objects.filter(academic_year=year, program=program, name__iexact=program)
    for old in legacy:
        teacher_ids = list(old.teachers.values_list("pk", flat=True))
        for g in classes:
            g.teachers.add(*teacher_ids)
        old.delete()
    program_groups = StudentGroup.objects.filter(academic_year=year, program=program)
    if reset:
        for g in program_groups:
            g.students.clear()
    # « Déjà placé » = déjà dans une classe de CE parcours cette année.
    taken = set(
        program_groups.filter(students__isnull=False).values_list("students", flat=True)
    )
    pool = [u for u in _students(program) if u.pk not in taken]
    sizes = {g.pk: g.students.count() for g in classes}
    for user in pool:
        # Changement de parcours : il quitte les classes d'un autre parcours.
        for old in user.student_groups.filter(academic_year=year).exclude(program=program):
            old.students.remove(user)
        target = min(classes, key=lambda g: (sizes[g.pk], classes.index(g)))
        target.students.add(user)
        sizes[target.pk] += 1
    return len(pool), classes


def current_class(user, year=None):
    """Classe de l'étudiant pour l'année (ou None)."""
    year = year or StudentGroup.current_year()
    return user.student_groups.filter(academic_year=year).order_by("name").first()


def class_map(user_ids, year=None):
    """{user_id: nom de classe} pour l'année."""
    year = year or StudentGroup.current_year()
    through = StudentGroup.students.through
    rows = through.objects.filter(
        user_id__in=list(user_ids), studentgroup__academic_year=year
    ).values_list("user_id", "studentgroup__name")
    return dict(rows)


def auto_assign(user, year=None):
    """Place l'étudiant dans la classe la moins remplie de son parcours.

    Ne fait rien tant que l'admin n'a pas créé les classes du parcours.
    Quitte les classes d'un autre parcours (changement de parcours).
    Retourne la classe attribuée (ou déjà occupée), sinon None.
    """
    profile = getattr(user, "profile", None)
    if not profile or profile.role != UserProfile.Role.STUDENT or not profile.academic_level:
        return None
    if not user.is_active:
        return None
    year = year or StudentGroup.current_year()
    program = profile.academic_level
    mine = list(user.student_groups.filter(academic_year=year))
    for g in mine:
        if g.program != program:
            g.students.remove(user)
    kept = [g for g in mine if g.program == program]
    if kept:
        return kept[0]
    classes = program_classes(program, year)
    if not classes:
        return None
    sizes = dict(
        StudentGroup.objects.filter(pk__in=[g.pk for g in classes])
        .annotate(n=Count("students")).values_list("pk", "n")
    )
    target = min(classes, key=lambda g: (sizes.get(g.pk, 0), classes.index(g)))
    target.students.add(user)
    return target


@receiver(post_save, sender=UserProfile)
def _auto_assign_class(sender, instance, created, raw=False, **kwargs):
    """Affectation automatique à chaque création / modification du profil étudiant."""
    if raw:
        return
    try:
        auto_assign(instance.user)
    except Exception:  # l'affectation ne doit jamais bloquer l'enregistrement d'un profil
        import logging

        logging.getLogger("unisphere").exception("Affectation automatique de classe impossible")
