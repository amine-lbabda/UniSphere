from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import (
    HttpRequest,
    JsonResponse,
)
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)
from livekit import api

from .forms import *


class EventsCreateView(LoginRequiredMixin, EventParticipantFormSetMixin, CreateView):
    model = Evenements
    form_class = EventsForm
    template_name = "Events/form.html"
    context_object_name = "event"
    success_url = reverse_lazy("events:liste")

    def form_valid(self, form):
        res = super().form_valid(form)
        event = self.object
        if event and event.pk and event.type_evenement == "online":
            async_to_sync(event.create_link_event)()
            event.online_link = self.request.build_absolute_uri(
                reverse("events:meeting", kwargs={"pk": event.pk})
            )
            event.save(update_fields=["room_name", "room_sid", "online_link"])
        return res


class EventsViewList(ListView):
    model = Evenements
    template_name = "Events/list.html"
    context_object_name = "events"


class EventsUpdateView(LoginRequiredMixin, EventParticipantFormSetMixin, UpdateView):
    model = Evenements
    form_class = EventsForm
    template_name = "Events/form.html"
    context_object_name = "event"
    success_url = reverse_lazy("events:liste")


class EventsDeleteView(LoginRequiredMixin, DeleteView):
    model = Evenements
    template_name = "Events/confirm_delete.html"
    context_object_name = "event"
    success_url = reverse_lazy("events:liste")


class EventMeetingView(DetailView):
    model = Evenements
    template_name = "Events/meeting.html"
    context_object_name = "event"

    def get_queryset(self):
        return (
            super().get_queryset().filter(type_evenement="online").exclude(room_name="")
        )


class MeetingTokenView(LoginRequiredMixin, View):
    http_method_names: typing.ClassVar = ["post"]  # noqa: RUF012

    def post(self, request: HttpRequest[Utilisateur], pk):
        event = get_object_or_404(
            Evenements.objects.filter(type_evenement="online").exclude(room_name=""),
            pk=pk,
        )
        if not event.participants.filter(pk=request.user.pk).exists():
            return JsonResponse({"error": "Not allowed to join."}, status=403)
        token = (
            api.AccessToken(
                settings.LIVEKIT_API_KEY,
                settings.LIVEKIT_API_SECRET,
            )
            .with_identity(str(request.user.pk))
            .with_name(request.user.get_full_name() or request.user.get_username())
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=event.room_name,
                    can_publish=True,
                    can_subscribe=True,
                )
            )
            .to_jwt()
        )
        return JsonResponse(
            {
                "token": token,
                "server_url": settings.LIVEKIT_URL,
                "room_name": event.room_name,
            },
            status=200,
        )

    def handle_no_permission(self):
        return JsonResponse({"error": "Please sign in to join !"}, status=401)
