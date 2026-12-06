from .models import Notification
from .roles import get_profile, user_is_admin, user_is_student, user_is_teacher


def notifications(request):
    ctx = {
        "unread_notifications": 0,
        "is_teacher": False,
        "is_student": False,
        "is_admin": False,
        "user_profile": None,
    }
    if request.user.is_authenticated:
        ctx["unread_notifications"] = Notification.objects.filter(
            recipient=request.user, is_read=False
        ).count()
        ctx["is_admin"] = user_is_admin(request.user)
        ctx["is_teacher"] = user_is_teacher(request.user)
        ctx["is_student"] = user_is_student(request.user)
        ctx["user_profile"] = get_profile(request.user)
    return ctx


def assistant(request):
    """Assistant de guidage + permissions de l'utilisateur pour les templates."""
    if not request.user.is_authenticated:
        return {"assistant_enabled": False, "user_perms": set()}
    from .assistant import suggestions_for
    from .permissions import user_permissions

    perms = user_permissions(request.user)
    return {
        "assistant_enabled": "use_assistant" in perms,
        "assistant_tips": suggestions_for(request.user),
        "user_perms": perms,
    }


def ui_preferences(request):
    """Apparence choisie dans Paramètres, appliquée à toutes les pages."""
    if not request.user.is_authenticated:
        return {"ui_prefs": None}
    from .models import UserPreferences

    prefs = UserPreferences.objects.filter(user=request.user).first()
    return {"ui_prefs": prefs}


def impersonation(request):
    """Bandeau rouge quand un admin utilise « Se connecter en tant que… »."""
    if not request.user.is_authenticated or "impersonator_id" not in request.session:
        return {}
    from .admin_tools import impersonator

    admin = impersonator(request)
    return {"impersonator": admin} if admin else {}
