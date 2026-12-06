from django.contrib import admin, messages
from django.shortcuts import redirect

from .models import Discussions, Evenements
from .services import provision_event_room


@admin.register(Evenements)
class EvenementsAdmin(admin.ModelAdmin):
    exclude = ("online_link", "room_name", "room_sid")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        provision_event_room(obj, request)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except ValueError as error:
            self.message_user(request, str(error), level=messages.ERROR)
            return redirect(request.path)


admin.site.register(Discussions)
