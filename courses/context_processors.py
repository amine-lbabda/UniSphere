from django.urls import reverse

from .models import Notification, UserProfile
from .navigation import SPACES, build_context, build_nav, detect_space, group_nav
from .roles import get_profile


def notifications(request):
    cached = getattr(request, "_us_base_ctx", None)
    if cached is not None:  # déjà calculé pour cette requête (utilisé par shell)
        return cached
    ctx = {
        "unread_notifications": 0,
        "is_teacher": False,
        "is_student": False,
        "is_admin": False,
        "user_profile": None,
    }
    if request.user.is_authenticated:
        # Un seul get_profile par requête (au lieu de quatre auparavant)
        profile = get_profile(request.user)
        role = profile.role if profile else None
        is_admin = request.user.is_superuser or role == UserProfile.Role.ADMIN
        ctx["unread_notifications"] = Notification.objects.filter(
            recipient=request.user, is_read=False
        ).count()
        ctx["is_admin"] = is_admin
        ctx["is_teacher"] = is_admin or role == UserProfile.Role.TEACHER
        ctx["is_student"] = role == UserProfile.Role.STUDENT
        ctx["user_profile"] = profile
    request._us_base_ctx = ctx
    return ctx


def shell(request):
    """
    Données de la coquille UniSphere : espace courant, sidebar, barre de
    contexte (espace › classe › module › section) et action rapide.
    """
    match = getattr(request, "resolver_match", None)
    if not request.user.is_authenticated or not match:
        return {}
    base = notifications(request)
    # Pages des autres applications (idées, clubs…) : même barre latérale,
    # leurs routes sont reconnues sous la forme « espace:nom ».
    url_name = match.url_name or ""
    if match.namespace and match.namespace != "courses":
        url_name = f"{match.namespace}:{url_name}"
    space = detect_space(url_name, base["is_admin"], base["is_teacher"], base["is_student"])
    if not space:
        return {}

    unread_messages = 0
    if space in ("student", "teacher"):
        from .messaging import unread_message_count

        unread_messages = unread_message_count(request.user)
    from .permissions import user_permissions

    nav = build_nav(
        space, url_name, base["unread_notifications"], unread_messages,
        params=request.GET, perms=user_permissions(request.user),
    )
    trail, current, class_code = build_context(request, space, url_name, match.kwargs)
    if not current:
        current = next(
            (it["label"] for s in nav for it in s["items"] if it["active"]), ""
        )

    quick_action = None
    if space == "teacher":
        quick_action = {
            "label": f"Créer un module en {class_code}" if class_code else "Créer un module",
            "url": (
                f"{reverse('courses:back_course_create')}?level={class_code}"
                if class_code
                else reverse("courses:back_course_list")
            ),
            "hint": "" if class_code else "Ouvrez d’abord une classe",
        }

    info = SPACES[space]
    return {
        "us_space": space,
        "us_space_label": info["label"],
        "us_space_icon": info["icon"],
        "us_space_url": reverse(info["home"]),
        "us_nav": nav,
        "us_nav_blocks": group_nav(nav),
        "us_trail": trail,
        "us_current": current,
        "us_class": class_code,
        "us_quick_action": quick_action,
    }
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
