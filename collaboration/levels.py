"""
Cohérence par niveau : un étudiant ne voit, ne rejoint et n'invite que des
groupes (et donc des projets) de sa propre classe.

* étudiant : son niveau (UserProfile.academic_level) ;
* enseignant : les classes qui lui sont affectées par l'administration ;
* administrateur : tous les niveaux.

Un membre actif garde toujours l'accès à ses propres groupes. Un groupe sans
niveau (créé par un enseignant ou un compte sans classe) reste ouvert à tous.
"""
from django.db.models import Q


def _profile(user):
    from courses.roles import get_profile
    return get_profile(user) if user and user.is_authenticated else None


def student_level(user):
    """Niveau de l'étudiant, ou '' pour un enseignant / administrateur."""
    profile = _profile(user)
    if profile and profile.is_student:
        return profile.academic_level or ''
    return ''


def visible_levels(user):
    """None = tous les niveaux (administrateur) ; sinon l'ensemble des codes visibles."""
    from courses.roles import user_is_admin, user_is_teacher
    if user_is_admin(user):
        return None
    if user_is_teacher(user):
        from courses.models import TeacherProgramAssignment
        return set(TeacherProgramAssignment.objects.filter(teacher=user).values_list('program_code', flat=True))
    level = student_level(user)
    return {level} if level else set()


def scope_groups(queryset, user):
    """Groupes visibles : ceux des niveaux autorisés, plus ceux dont l'utilisateur est membre."""
    levels = visible_levels(user)
    if levels is None:
        return queryset
    # Sous-requête (et non jointure) : une jointure sur members fausserait les
    # Count('members') déjà annotés sur le queryset (membres comptés en double).
    from .models import GroupMember
    mine = Q(pk__in=GroupMember.objects.filter(user=user, status='active').values('group_id'))
    return queryset.filter(Q(academic_level='') | Q(academic_level__in=levels) | mine)


def can_see_group(group, user):
    levels = visible_levels(user)
    if levels is None or not group.academic_level or group.academic_level in levels:
        return True
    return group.members.filter(user=user, status='active').exists()


def ensure_same_level(group, user, *, who='Vous'):
    """Refuse qu'un étudiant d'un autre niveau rejoigne un groupe de niveau défini."""
    level = student_level(user)
    if group.academic_level and level and level != group.academic_level:
        raise ValueError(
            f'{who} êtes en {level} : ce groupe est réservé aux étudiants de {group.academic_level}.'
            if who == 'Vous' else
            f'{who} est en {level} : ce groupe est réservé aux étudiants de {group.academic_level}.'
        )


def same_level_users(group, queryset):
    """Candidats à une invitation : étudiants du même niveau (si le groupe en a un)."""
    if not group.academic_level:
        return queryset
    return queryset.filter(profile__role='student', profile__academic_level=group.academic_level)
