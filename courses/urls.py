from django.urls import path

from . import (
    admin_views,
    analytics_views,
    builder_views,
    exercise_views,
    library_views,
    messaging,
    smart_views,
    views,
)

app_name = "courses"

urlpatterns = [
    # Public
    path("", views.front_home, name="front_home"),
    path("inscription/", views.signup, name="signup"),
    path("profil/", views.profile_view, name="profile"),
    path("profil/modifier/", views.profile_edit, name="profile_edit"),
    path("espace/", views.role_home, name="role_home"),
    path("catalogue/", views.front_catalog, name="front_catalog"),
    path("modules/<slug:slug>/", views.front_detail, name="front_detail"),
    path("modules/<slug:slug>/inscription/", views.front_enroll, name="front_enroll"),
    path("quiz/<int:pk>/", views.front_quiz_take, name="front_quiz_take"),
    path(
        "quiz/<int:quiz_pk>/resultat/<int:attempt_pk>/",
        views.front_quiz_result,
        name="front_quiz_result",
    ),
    path("notifications/", views.front_notifications, name="front_notifications"),
    path(
        "notifications/<int:pk>/lire/",
        views.front_notification_read,
        name="front_notification_read",
    ),
    path(
        "notifications/tout-lire/",
        views.front_notifications_read_all,
        name="front_notifications_read_all",
    ),
    # Messagerie étudiant ↔ enseignant
    path("messages/", messaging.messages_inbox, name="messages_inbox"),
    path("messages/<int:pk>/", messaging.messages_thread, name="messages_thread"),
    path("messages/<int:pk>/envoyer/", messaging.messages_send, name="messages_send"),
    path("messages/<int:pk>/nouveaux/", messaging.messages_poll, name="messages_poll"),
    path("messages/enseignant/<int:teacher_pk>/", messaging.messages_with_teacher, name="messages_with_teacher"),
    path("messages/enseignant/<int:teacher_pk>/envoyer/", messaging.messages_start, name="messages_start"),
    path("messages/piece/<int:pk>/", messaging.message_attachment, name="message_attachment"),
    # Étudiant
    path("etudiant/", views.student_dashboard, name="student_dashboard"),
    path("etudiant/dashboard/", views.student_charts, name="student_charts"),
    path("etudiant/ressources/", views.student_resources, name="student_resources"),
    path(
        "etudiant/ressources/<int:pk>/ouvrir/",
        views.student_resource_open,
        name="student_resource_open",
    ),
    path(
        "etudiant/ressources/<int:pk>/lu/",
        views.student_resource_seen,
        name="student_resource_seen",
    ),
    path("ressources/<int:pk>/fichier/", views.resource_file, name="resource_file"),
    path("etudiant/quiz/", views.student_quizzes, name="student_quizzes"),
    path("etudiant/resultats/", views.student_results, name="student_results"),
    path("etudiant/enseignants/", views.student_teachers, name="student_teachers"),
    path(
        "etudiant/certificats/",
        smart_views.student_certificates,
        name="student_certificates",
    ),
    path(
        "etudiant/certificats/<int:pk>/",
        smart_views.student_certificate_detail,
        name="student_certificate_detail",
    ),
    path(
        "modules/<slug:slug>/assistant/",
        smart_views.student_course_assistant,
        name="student_course_assistant",
    ),
    path(
        "modules/<slug:slug>/entrainement/",
        exercise_views.student_generate_practice_quiz,
        name="student_generate_practice_quiz",
    ),
    path(
        "etudiant/series/<int:pk>/",
        exercise_views.student_series_detail,
        name="student_series_detail",
    ),
    # Enseignant
    path("back/", views.back_dashboard, name="back_dashboard"),
    path("back/modules/", views.back_course_list, name="back_course_list"),
    path("back/modules/nouveau/", views.back_course_create, name="back_course_create"),
    path("back/modules/<int:pk>/", views.back_course_detail, name="back_course_detail"),
    path(
        "back/modules/<int:pk>/modifier/",
        views.back_course_edit,
        name="back_course_edit",
    ),
    path(
        "back/modules/<int:pk>/supprimer/",
        views.back_course_delete,
        name="back_course_delete",
    ),
    path(
        "back/modules/<int:pk>/statut/",
        views.back_course_status,
        name="back_course_status",
    ),
    path(
        "back/modules/<int:pk>/visibilite/",
        views.back_course_toggle_visibility,
        name="back_course_toggle_visibility",
    ),
    path(
        "back/modules/<int:pk>/apercu/",
        views.back_course_preview,
        name="back_course_preview",
    ),
    path(
        "back/modules/<int:pk>/analytics/",
        analytics_views.back_course_analytics,
        name="back_course_analytics",
    ),
    path(
        "back/modules/<int:pk>/generer-quiz/",
        smart_views.back_generate_quiz,
        name="back_generate_quiz",
    ),
    path(
        "back/chapters/<int:pk>/generer-serie/",
        exercise_views.back_generate_exercise_series,
        name="back_generate_exercise_series",
    ),
    path(
        "back/series/<int:pk>/",
        exercise_views.back_series_detail,
        name="back_series_detail",
    ),
    path(
        "back/series/<int:pk>/publier/",
        exercise_views.back_series_toggle_publish,
        name="back_series_toggle_publish",
    ),
    path(
        "back/rendus/<int:pk>/",
        exercise_views.back_submission_grade,
        name="back_submission_grade",
    ),
    path(
        "back/modules/<int:pk>/rendus/",
        exercise_views.back_course_submissions,
        name="back_course_submissions",
    ),
    path(
        "back/chapters/<int:pk>/generer-resume/",
        smart_views.back_generate_chapter_summary,
        name="back_generate_chapter_summary",
    ),
    path(
        "back/rappels-echeances/",
        smart_views.back_send_deadline_reminders,
        name="back_send_deadline_reminders",
    ),
    path(
        "back/ressources/<int:pk>/apercu/",
        views.back_resource_preview,
        name="back_resource_preview",
    ),
    path(
        "back/quiz/<int:pk>/apercu/",
        views.back_quiz_preview,
        name="back_quiz_preview",
    ),
    path(
        "back/modules/<int:pk>/builder/",
        builder_views.back_course_builder,
        name="back_course_builder",
    ),
    path(
        "back/modules/<int:course_pk>/builder/chapters/",
        builder_views.back_chapter_create,
        name="back_chapter_create",
    ),
    path(
        "back/modules/<int:pk>/builder/reorder/",
        builder_views.back_course_builder_reorder,
        name="back_course_builder_reorder",
    ),
    path(
        "back/chapters/<int:pk>/",
        builder_views.back_chapter_detail,
        name="back_chapter_detail",
    ),
    path(
        "back/chapters/<int:pk>/edit/",
        builder_views.back_chapter_edit,
        name="back_chapter_edit",
    ),
    path(
        "back/chapters/<int:pk>/rename/",
        builder_views.back_chapter_rename,
        name="back_chapter_rename",
    ),
    path(
        "back/chapters/<int:pk>/delete/",
        builder_views.back_chapter_delete,
        name="back_chapter_delete",
    ),
    path(
        "back/modules/<int:course_pk>/ressources/nouveau/",
        views.back_resource_create,
        name="back_resource_create",
    ),
    path(
        "back/ressources/",
        library_views.back_resource_library,
        name="back_resource_library",
    ),
    path(
        "back/ressources/nouveau/",
        library_views.back_resource_create_standalone,
        name="back_resource_create_standalone",
    ),
    path(
        "back/ressources/<int:pk>/modifier/",
        views.back_resource_edit,
        name="back_resource_edit",
    ),
    path(
        "back/ressources/<int:pk>/supprimer/",
        views.back_resource_delete,
        name="back_resource_delete",
    ),
    path(
        "back/ressources/<int:pk>/visibilite/",
        views.back_resource_toggle_visibility,
        name="back_resource_toggle_visibility",
    ),
    path(
        "back/ressources/<int:pk>/publication/",
        library_views.back_resource_set_visibility,
        name="back_resource_set_visibility",
    ),
    path(
        "back/modules/<int:course_pk>/quiz/nouveau/",
        views.back_quiz_create,
        name="back_quiz_create",
    ),
    path("back/quiz/", views.back_quizzes, name="back_quizzes"),
    path(
        "back/quiz/nouveau/",
        views.back_quiz_create_standalone,
        name="back_quiz_create_standalone",
    ),
    path("back/quiz/<int:pk>/", views.back_quiz_detail, name="back_quiz_detail"),
    path(
        "back/quiz/<int:pk>/publication/",
        views.back_quiz_toggle_publish,
        name="back_quiz_toggle_publish",
    ),
    path(
        "back/quiz/<int:pk>/modifier/",
        views.back_quiz_edit,
        name="back_quiz_edit",
    ),
    path(
        "back/quiz/<int:pk>/supprimer/",
        views.back_quiz_delete,
        name="back_quiz_delete",
    ),
    path(
        "back/quiz/<int:quiz_pk>/questions/nouveau/",
        views.back_question_create,
        name="back_question_create",
    ),
    path(
        "back/questions/<int:pk>/supprimer/",
        views.back_question_delete,
        name="back_question_delete",
    ),
    path("back/etudiants/", views.back_students, name="back_students"),
    # Console admin UniSphere
    path("console/", admin_views.admin_dashboard, name="admin_dashboard"),
    path("console/utilisateurs/", admin_views.admin_users, name="admin_users"),
    path("console/classes/", admin_views.admin_classes, name="admin_classes"),
    path("console/classes/<str:code>/", admin_views.admin_class_detail, name="admin_class_detail"),
    path("console/classes/<str:code>/enseignants/", admin_views.admin_class_assign, name="admin_class_assign"),
    path("console/enseignants/", admin_views.admin_teachers, name="admin_teachers"),
    path(
        "console/utilisateurs/nouveau/",
        admin_views.admin_user_create,
        name="admin_user_create",
    ),
    path(
        "console/utilisateurs/<int:pk>/",
        admin_views.admin_user_detail,
        name="admin_user_detail",
    ),
    path(
        "console/utilisateurs/<int:pk>/modifier/",
        admin_views.admin_user_edit,
        name="admin_user_edit",
    ),
    path(
        "console/utilisateurs/<int:pk>/supprimer/",
        admin_views.admin_user_delete,
        name="admin_user_delete",
    ),
    path(
        "console/utilisateurs/<int:pk>/statut/",
        admin_views.admin_user_toggle_active,
        name="admin_user_toggle_active",
    ),
    path(
        "console/utilisateurs/<int:pk>/classes/",
        admin_views.admin_user_assign_programs,
        name="admin_user_assign_programs",
    ),
    path("console/modules/", admin_views.admin_courses, name="admin_courses"),
    path(
        "console/modules/nouveau/",
        admin_views.admin_course_create,
        name="admin_course_create",
    ),
    path(
        "console/modules/<int:pk>/modifier/",
        admin_views.admin_course_edit,
        name="admin_course_edit",
    ),
    path(
        "console/modules/<int:pk>/supprimer/",
        admin_views.admin_course_delete,
        name="admin_course_delete",
    ),
    path(
        "console/modules/<int:pk>/statut/",
        admin_views.admin_course_status,
        name="admin_course_status",
    ),
    path(
        "console/ressources/",
        admin_views.admin_resources,
        name="admin_resources",
    ),
    path(
        "console/ressources/nouveau/",
        admin_views.admin_resource_create,
        name="admin_resource_create",
    ),
    path(
        "console/ressources/<int:pk>/modifier/",
        admin_views.admin_resource_edit,
        name="admin_resource_edit",
    ),
    path(
        "console/ressources/<int:pk>/supprimer/",
        admin_views.admin_resource_delete,
        name="admin_resource_delete",
    ),
    path("console/quiz/", admin_views.admin_quizzes, name="admin_quizzes"),
    path(
        "console/quiz/nouveau/",
        admin_views.admin_quiz_create,
        name="admin_quiz_create",
    ),
    path(
        "console/quiz/<int:pk>/",
        admin_views.admin_quiz_detail,
        name="admin_quiz_detail",
    ),
    path(
        "console/quiz/<int:pk>/modifier/",
        admin_views.admin_quiz_edit,
        name="admin_quiz_edit",
    ),
    path(
        "console/quiz/<int:pk>/supprimer/",
        admin_views.admin_quiz_delete,
        name="admin_quiz_delete",
    ),
    path(
        "console/quiz/<int:quiz_pk>/questions/nouveau/",
        admin_views.admin_question_create,
        name="admin_question_create",
    ),
    path(
        "console/questions/<int:pk>/supprimer/",
        admin_views.admin_question_delete,
        name="admin_question_delete",
    ),
    path(
        "console/inscriptions/",
        admin_views.admin_enrollments,
        name="admin_enrollments",
    ),
    path(
        "console/inscriptions/<int:pk>/supprimer/",
        admin_views.admin_enrollment_delete,
        name="admin_enrollment_delete",
    ),
    path(
        "console/departements/",
        admin_views.admin_categories,
        name="admin_categories",
    ),
    path(
        "console/alertes/",
        admin_views.admin_notifications,
        name="admin_notifications",
    ),
]
