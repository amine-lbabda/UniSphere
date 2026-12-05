from django.contrib import admin, messages
from django.http import HttpRequest
from django.core.exceptions import ValidationError
from .models import *
from django.db.models import QuerySet


# Register your models here.
@admin.register(Clubs)
class ClubsAdmin(admin.ModelAdmin):
    list_display = ("name", "Active", "membership_fee", "accepted")
    readonly_fields = ("free_club", "appealing_owner")

    @admin.action(description="Accept a club ")
    def set_clubs_to_accepted(self, req: HttpRequest, queryset: QuerySet[Clubs]):
        list_clubs_pending = queryset.filter(accepted=False)
        list_ignored_clubs = queryset.exclude(accepted=True).count()
        errors = []
        compteur = 0
        for club in list_clubs_pending:
            club.status = "acccepted"
            club.accepted = True
            try:
                club.save()
                compteur += 1
            except ValidationError as err:
                errors.append(f"{club.id}: Erreur:{err.messages}")
        if compteur:
            self.message_user(req, "All clubs have been accepted !", messages.SUCCESS)
        if list_ignored_clubs:
            self.message_user(req, "Clubs already accepted !", messages.WARNING)
        for e in errors:
            self.message_user(req, e, messages.ERROR)

    actions = ["set_clubs_to_accepted"]
