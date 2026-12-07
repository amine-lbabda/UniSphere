from django.contrib import admin

from .models import (
    Category,
    Certificate,
    Choice,
    Course,
    CourseChapter,
    Enrollment,
    ExerciseItem,
    ExerciseSeries,
    ExerciseSubmission,
    ExerciseSubmissionFile,
    Notification,
    Question,
    Quiz,
    QuizAttempt,
    Resource,
    TeacherProgramAssignment,
    UserProfile,
)


@admin.register(TeacherProgramAssignment)
class TeacherProgramAssignmentAdmin(admin.ModelAdmin):
    list_display = ("teacher", "program_code", "created_at")
    list_filter = ("program_code",)
    search_fields = ("teacher__username", "teacher__email", "program_code")


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "academic_level", "student_id", "phone")
    list_filter = ("role", "academic_level")
    search_fields = ("user__username", "user__email", "student_id", "phone")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "color")
    prepopulated_fields = {"slug": ("name",)}


class ResourceInline(admin.TabularInline):
    model = Resource
    extra = 0


class CourseChapterInline(admin.TabularInline):
    model = CourseChapter
    extra = 0


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "status", "level", "instructor", "updated_at")
    list_filter = ("status", "level", "category")
    search_fields = ("title", "code", "description")
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ("required_courses",)
    inlines = [CourseChapterInline, ResourceInline]


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ("code", "student", "course", "score_average", "issued_at")
    list_filter = ("course__level", "issued_at")
    search_fields = ("code", "student__username", "course__code", "course__title")
    readonly_fields = ("code", "issued_at")


@admin.register(CourseChapter)
class CourseChapterAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "order", "created_at")
    list_filter = ("course",)
    search_fields = ("title", "course__code", "course__title")


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "course",
        "chapter",
        "resource_type",
        "target_level",
        "order",
        "is_required",
    )
    list_filter = ("resource_type", "target_level", "is_required")
    search_fields = ("title", "course__title")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "enrolled_at")
    list_filter = ("course",)


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 2


class QuestionInline(admin.StackedInline):
    model = Question
    extra = 0


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "course",
        "chapter",
        "order",
        "is_published",
        "is_practice",
        "passing_score",
        "due_date",
    )
    list_filter = ("is_published", "is_practice", "course")
    inlines = [QuestionInline]


class ExerciseItemInline(admin.StackedInline):
    model = ExerciseItem
    extra = 0


@admin.register(ExerciseSeries)
class ExerciseSeriesAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "course",
        "chapter",
        "is_published",
        "max_score",
        "generated_by_ai",
    )
    list_filter = ("is_published", "generated_by_ai", "course")
    inlines = [ExerciseItemInline]


class ExerciseSubmissionFileInline(admin.TabularInline):
    model = ExerciseSubmissionFile
    extra = 0


@admin.register(ExerciseSubmission)
class ExerciseSubmissionAdmin(admin.ModelAdmin):
    list_display = ("student", "series", "status", "score", "submitted_at", "graded_at")
    list_filter = ("status", "series__course")
    search_fields = ("student__username", "series__title")
    inlines = [ExerciseSubmissionFileInline]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("text", "quiz", "points", "order")
    inlines = [ChoiceInline]


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = ("student", "quiz", "score", "passed", "completed_at")
    list_filter = ("passed", "quiz")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "level", "is_read", "created_at")
    list_filter = ("level", "is_read")


from .models import LoginHistory, RolePermission, UserActivity  # noqa: E402


@admin.register(LoginHistory)
class LoginHistoryAdmin(admin.ModelAdmin):
    list_display = ("created_at", "username", "event", "ip_address")
    list_filter = ("event",)
    search_fields = ("username", "ip_address")


@admin.register(UserActivity)
class UserActivityAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "kind", "label", "path")
    list_filter = ("kind",)
    search_fields = ("user__username", "label", "path")


@admin.register(RolePermission)
class RolePermissionAdmin(admin.ModelAdmin):
    list_display = ("role", "codename", "allowed")
    list_filter = ("role", "allowed")


from .models import PendingRegistration  # noqa: E402


@admin.register(PendingRegistration)
class PendingRegistrationAdmin(admin.ModelAdmin):
    list_display = ("username", "email", "academic_level", "created_at")
    search_fields = ("username", "email")
    exclude = ("password_hash", "token_hash", "face_descriptor")


from .models import StudyPair  # noqa: E402


@admin.register(StudyPair)
class StudyPairAdmin(admin.ModelAdmin):
    list_display = ("inviter", "invitee", "status", "created_at", "accepted_at")
    list_filter = ("status",)
    search_fields = ("inviter__username", "invitee__username")
    exclude = ("notes",)  # contenu privé du binôme


from .models import LoginAlert  # noqa: E402


@admin.register(LoginAlert)
class LoginAlertAdmin(admin.ModelAdmin):
    list_display = ("user", "status", "ip_address", "created_at")
    list_filter = ("status",)
    exclude = ("token_hash", "session_key")



from .models import Announcement, AttendanceSession  # noqa: E402


@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "teacher", "kind", "created_at", "closed_at")
    list_filter = ("kind",)


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("title", "sender", "audience", "recipients_count", "created_at")


from .models import AccountDeletionRequest, AuditLog, StudentGroup  # noqa: E402


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Lecture seule : le journal d'audit ne se modifie pas et ne s'efface pas."""

    list_display = ("created_at", "actor_label", "action", "target_label", "summary")
    list_filter = ("action",)
    search_fields = ("summary", "actor_label", "target_label")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StudentGroup)
class StudentGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "program", "academic_year")
    filter_horizontal = ("students", "teachers")


@admin.register(AccountDeletionRequest)
class AccountDeletionRequestAdmin(admin.ModelAdmin):
    list_display = ("user_label", "status", "created_at", "processed_at")
    list_filter = ("status",)
