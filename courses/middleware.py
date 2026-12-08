"""Suivi de l'activité utilisateur : enregistre les pages consultées et actions."""

import time

from django.conf import settings

from .models import UserActivity

# Libellés lisibles pour les vues principales.
VIEW_LABELS = {
    "student_dashboard": "Tableau de bord étudiant",
    "student_charts": "Statistiques étudiant",
    "student_resources": "Ressources",
    "student_quizzes": "Liste des quiz",
    "student_results": "Résultats",
    "student_matching": "Matching étudiants",
    "pair_list": "Mes binômes",
    "pair_space": "Espace binôme",
    "front_catalog": "Catalogue",
    "front_detail": "Fiche module",
    "front_enroll": "Inscription à un module",
    "front_quiz_take": "Passage de quiz",
    "front_quiz_result": "Résultat de quiz",
    "front_notifications": "Notifications",
    "profile": "Profil",
    "profile_edit": "Modification du profil",
    "back_dashboard": "Espace enseignant",
    "back_course_list": "Modules (enseignant)",
    "back_students": "Étudiants (enseignant)",
    "admin_dashboard": "Console admin",
    "admin_users": "Utilisateurs (admin)",
}

SKIP_PREFIXES = ("/static/", "/media/", "/admin/jsi18n/", "/favicon", "/assistant/")
SKIP_VIEWS = {"pair_chat", "pair_timer"}
DEDUP_SECONDS = 30


class ActivityTrackingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        self._pair_reminders(request)
        response = self.get_response(request)
        try:
            self._track(request, response)
        except Exception:  # le suivi ne doit jamais casser une page
            if settings.DEBUG:
                raise
        return response

    def _pair_reminders(self, request):
        """Rappels des tâches de binôme (veille de l'échéance), au plus toutes les 10 min."""
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or request.path.startswith(SKIP_PREFIXES):
            return
        try:
            from .pair_logic import maybe_send_reminders_for

            maybe_send_reminders_for(user)
        except Exception:  # un rappel ne doit jamais casser une page
            if settings.DEBUG:
                raise

    def _track(self, request, response):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return
        if response.status_code >= 400:
            return
        path = request.path
        if path.startswith(SKIP_PREFIXES):
            return
        match = getattr(request, "resolver_match", None)
        view_name = match.url_name if match else ""
        is_action = request.method in ("POST", "PUT", "PATCH", "DELETE")
        if not is_action and request.method != "GET":
            return
        if view_name in SKIP_VIEWS:  # rafraîchissements automatiques (discussion)
            return

        # Évite d'enregistrer les rechargements successifs de la même page.
        if not is_action and hasattr(request, "session"):
            last = request.session.get("_last_activity")
            now = time.time()
            if last and last[0] == path and now - last[1] < DEDUP_SECONDS:
                return
            request.session["_last_activity"] = [path, now]

        label = VIEW_LABELS.get(view_name, "")
        if not label:
            label = (view_name or path).replace("_", " ").strip("/ ").capitalize()
        UserActivity.objects.create(
            user=user,
            kind=UserActivity.Kind.ACTION if is_action else UserActivity.Kind.VIEW,
            path=path[:300],
            view_name=(view_name or "")[:120],
            label=label[:200],
            method=request.method,
        )


class ImpersonationGuardMiddleware:
    """
    Pendant « Se connecter en tant que… », l'admin voit tout mais ne peut pas
    toucher aux secrets de la personne (mot de passe, Face ID, appareils, export).
    """

    BLOCKED = {
        "settings_logout_others", "settings_logout_device", "settings_export",
        "face_enroll", "face_disable",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and "impersonator_id" in request.session:
            from django.contrib import messages
            from django.shortcuts import redirect
            from django.urls import Resolver404, resolve

            try:
                name = resolve(request.path_info).url_name
            except Resolver404:
                name = ""
            blocked = name in self.BLOCKED and (request.method == "POST" or name == "settings_export")
            if name == "settings" and request.method == "POST" and request.POST.get("section") in ("password",):
                blocked = True
            if name == "logout":  # « Déconnexion » = revenir à son compte admin
                from .admin_tools import stop_impersonation

                if stop_impersonation(request):
                    messages.info(request, "👋 Vous êtes revenu(e) à votre compte administrateur.")
                    return redirect("courses:admin_users")
            if blocked:
                messages.error(request, "⛔ Action interdite en mode « Se connecter en tant que » (données sensibles de la personne).")
                return redirect(request.META.get("HTTP_REFERER") or "courses:role_home")
        return self.get_response(request)
