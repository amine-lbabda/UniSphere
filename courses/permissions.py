"""
Gestion des permissions par rôle.

Chaque permission a une valeur par défaut par rôle ; l'administrateur peut
la modifier depuis la console (/console/permissions/). Les valeurs modifiées
sont stockées dans RolePermission. Les superutilisateurs ont toujours tout.
"""

from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect

from .models import RolePermission, UserProfile

S, T, A = UserProfile.Role.STUDENT, UserProfile.Role.TEACHER, UserProfile.Role.ADMIN

# codename: (libellé, groupe, rôles autorisés par défaut)
PERMISSIONS = {
    "view_catalog": ("Consulter le catalogue des modules", "Modules", {S, T, A}),
    "take_quizzes": ("Passer des quiz", "Évaluations", {S}),
    "use_matching": ("Matching intelligent entre étudiants", "Intelligence", {S}),
    "use_assistant": ("Utiliser le Guide UniSphere (aide à la navigation)", "Intelligence", {S, T, A}),
    "manage_courses": ("Créer / modifier ses modules", "Modules", {T, A}),
    "manage_resources": ("Gérer les ressources", "Modules", {T, A}),
    "manage_quizzes": ("Gérer les quiz", "Évaluations", {T, A}),
    "view_student_insights": ("Voir l’analyse des étudiants (accompagnement)", "Suivi", {T, A}),
    "manage_attendance": ("Relever la présence par carte étudiant", "Suivi", {T, A}),
    "send_announcements": ("Envoyer des annonces à ses étudiants", "Communication", {T, A}),
    "manage_users": ("Gérer les utilisateurs (CRUD)", "Administration", {A}),
    "view_login_history": ("Voir l’historique des connexions", "Administration", {A}),
    "manage_permissions": ("Gérer les permissions", "Administration", {A}),
}

# Permissions qui ne peuvent jamais être retirées à l'admin (évite de se bloquer).
LOCKED_FOR_ADMIN = {"manage_permissions", "manage_users"}


def default_allowed(role, codename):
    meta = PERMISSIONS.get(codename)
    return bool(meta and role in meta[2])


def role_matrix():
    """{codename: {role: bool}} avec les surcharges en base."""
    overrides = {
        (rp.role, rp.codename): rp.allowed for rp in RolePermission.objects.all()
    }
    matrix = {}
    for code in PERMISSIONS:
        matrix[code] = {
            role: overrides.get((role, code), default_allowed(role, code))
            for role, _ in UserProfile.Role.choices
        }
        if UserProfile.Role.ADMIN in matrix[code] and code in LOCKED_FOR_ADMIN:
            matrix[code][UserProfile.Role.ADMIN] = True
    return matrix


def _user_role(user):
    from .roles import get_profile

    profile = get_profile(user)
    return profile.role if profile else None


def has_perm(user, codename):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    role = _user_role(user)
    if role == UserProfile.Role.ADMIN and codename in LOCKED_FOR_ADMIN:
        return True
    override = (
        RolePermission.objects.filter(role=role, codename=codename)
        .values_list("allowed", flat=True)
        .first()
    )
    if override is not None:
        return override
    return default_allowed(role, codename)


def user_permissions(user):
    """Ensemble des codenames autorisés pour l'utilisateur (pour les templates)."""
    if not user.is_authenticated:
        return set()
    if user.is_superuser:
        return set(PERMISSIONS)
    role = _user_role(user)
    matrix = role_matrix()
    return {code for code, roles in matrix.items() if roles.get(role)}


def permission_required(codename):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("login")
            if not has_perm(request.user, codename):
                messages.error(
                    request,
                    f"Permission refusée : « {PERMISSIONS[codename][0]} ».",
                )
                return redirect("courses:role_home")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
