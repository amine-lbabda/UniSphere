from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from courses import auth_views as uni_auth
from courses import security_views
from courses.forms import UniSphereLoginForm, UniSpherePasswordResetForm, UniSphereSetPasswordForm


urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "connexion/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            authentication_form=UniSphereLoginForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path("connexion/camera/", uni_auth.face_login, name="face_login"),
    path("securite/alerte/<str:token>/", security_views.login_alert_review, name="login_alert_review"),
    path("carte/scanner/", security_views.card_scanner, name="card_scanner"),
    path("carte/ouvrir/", security_views.card_scan_resume, name="card_scan_resume"),
    path("carte/verifier/<str:token>/", security_views.verify_student_card, name="verify_student_card"),
    # Vérification de l'email ESPRIT à l'inscription
    path("verification/envoyee/", uni_auth.verification_sent, name="verification_sent"),
    path("verification/renvoyer/", uni_auth.resend_verification, name="resend_verification"),
    path("compte/activer/<str:token>/", uni_auth.activate_account, name="activate_account"),
    path("verification/<uidb64>/<token>/", uni_auth.verify_email, name="verify_email"),
    path(
        "inscription/confirmer/<str:token>/",
        uni_auth.confirm_registration,
        name="confirm_registration",
    ),
    # Mot de passe oublié — vues Django (jeton signé, usage unique, expire)
    path(
        "mot-de-passe-oublie/",
        auth_views.PasswordResetView.as_view(
            template_name="registration/password_reset_form.html",
            email_template_name="registration/password_reset_email.txt",
            html_email_template_name="registration/password_reset_email.html",
            subject_template_name="registration/password_reset_subject.txt",
            form_class=UniSpherePasswordResetForm,
        ),
        name="password_reset",
    ),
    path(
        "mot-de-passe-oublie/envoye/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="registration/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "reinitialiser/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="registration/password_reset_confirm.html",
            form_class=UniSphereSetPasswordForm,
        ),
        name="password_reset_confirm",
    ),
    path(
        "reinitialiser/termine/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="registration/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
    path(
        "deconnexion/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
    path("clubs/", include("ClubsApp.urls")),
    path("events/", include("EventsApp.urls")),
    path('ideas/', include('IdeasApp.urls')),
    path('collaboration/', include('collaboration.urls')),
    path("", include("courses.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
