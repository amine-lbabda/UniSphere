from typing import ClassVar

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib import messages
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import (
    HttpRequest,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)
from livekit import api

from ClubsApp.models import ClubsMembersBoard

from .forms import DiscussionForm, EventParticipantFormSetMixin, EventsForm
from .models import Discussions, Evenements
from .querysets import event_list_queryset
from .services import LIVEKIT_CONFIGURATION_ERROR, provision_event_room


class ClubChairEventAccessMixin:
    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.is_superuser:
            return queryset
        return queryset.filter(
            club__clubsmembersboard__member_id=self.request.user.pk,
            club__clubsmembersboard__board_role__iexact="chair",
        ).distinct()


class EventFormUserMixin:
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs


class ClubChairRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_superuser or ClubsMembersBoard.objects.filter(
            member_id=self.request.user.pk,
            board_role__iexact="chair",
        ).exists()


class LiveKitProvisioningMixin:
    def form_valid(self, form):
        creates_room = (
            form.instance.type_evenement == "online"
            and not getattr(self.object, "room_name", "")
        )
        if creates_room and not all(
            (
                settings.LIVEKIT_URL,
                settings.LIVEKIT_API_KEY,
                settings.LIVEKIT_API_SECRET,
            )
        ):
            form.add_error(
                None,
                LIVEKIT_CONFIGURATION_ERROR,
            )
            return self.form_invalid(form)

        original_pk = getattr(self.object, "pk", None)
        try:
            with transaction.atomic():
                response = super().form_valid(form)
                event = self.object
                if event and event.pk:
                    provision_event_room(event, self.request)
                return response
        except ValueError as error:
            self.object = (
                self.get_queryset().get(pk=original_pk) if original_pk else None
            )
            form.add_error(None, str(error))
            return self.form_invalid(form)


class EventsCreateView(
    LoginRequiredMixin,
    ClubChairRequiredMixin,
    ClubChairEventAccessMixin,
    EventFormUserMixin,
    LiveKitProvisioningMixin,
    EventParticipantFormSetMixin,
    CreateView,
):
    model = Evenements
    form_class = EventsForm
    template_name = "Events/form.html"
    context_object_name = "event"
    success_url = reverse_lazy("events:liste")


class EventsViewList(ListView):
    model = Evenements
    template_name = "Events/list.html"
    context_object_name = "events"

    def get_queryset(self):
        return event_list_queryset(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["can_create_event"] = user.is_authenticated and (
            user.is_superuser
            or ClubsMembersBoard.objects.filter(
                member_id=user.pk,
                board_role__iexact="chair",
            ).exists()
        )
        return context


class EventsUpdateView(
    LoginRequiredMixin,
    ClubChairEventAccessMixin,
    EventFormUserMixin,
    LiveKitProvisioningMixin,
    EventParticipantFormSetMixin,
    UpdateView,
):
    model = Evenements
    form_class = EventsForm
    template_name = "Events/form.html"
    context_object_name = "event"
    success_url = reverse_lazy("events:liste")


class EventsDeleteView(LoginRequiredMixin, ClubChairEventAccessMixin, DeleteView):
    model = Evenements
    template_name = "Events/confirm_delete.html"
    context_object_name = "event"
    success_url = reverse_lazy("events:liste")


class EventEnrollmentView(LoginRequiredMixin, View):
    def post(self, request, pk):
        event = get_object_or_404(Evenements, pk=pk)
        is_organizer_board_member = ClubsMembersBoard.objects.filter(
            club_id=event.club_id,
            member_id=request.user.pk,
        ).exists()
        if is_organizer_board_member:
            messages.info(
                request,
                "Les membres du bureau organisateur ne peuvent pas s’inscrire à cet événement.",
            )
        elif event.paid_event:
            messages.warning(
                request,
                "L'inscription à cet événement payant n'est pas encore disponible.",
            )
        else:
            event.participants.add(request.user)
            messages.success(request, "Vous êtes inscrit à cet événement.")
        next_url = request.POST.get("next")
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("events:liste")


class EventDiscussionView(LoginRequiredMixin, DetailView):
    model = Evenements
    template_name = "Events/discussion.html"
    context_object_name = "event"

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.is_superuser:
            return queryset
        return queryset.filter(
            Q(participants__pk=self.request.user.pk)
            | Q(
                club__clubsmembersboard__member_id=self.request.user.pk,
                club__clubsmembersboard__board_role__iexact="chair",
            )
        ).distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("form", DiscussionForm())
        context["discussions"] = (
            self.object.discussions.filter(parent__isnull=True)
            .select_related("author")
            .prefetch_related("replies__author")
        )
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = DiscussionForm(request.POST)
        if form.is_valid():
            discussion = form.save(commit=False)
            discussion.event = self.object
            discussion.author = request.user
            discussion.save()
            messages.success(request, "Votre message a été publié.")
            return redirect("events:discussion", pk=self.object.pk)
        return self.render_to_response(self.get_context_data(form=form))


class DiscussionOwnerMixin(LoginRequiredMixin):
    model = Discussions
    context_object_name = "discussion"
    http_method_names = ["get", "post"]

    def get_queryset(self):
        return Discussions.objects.filter(
            event_id=self.kwargs["event_pk"],
            author=self.request.user,
        ).select_related("event")

    def get_success_url(self):
        return reverse("events:discussion", kwargs={"pk": self.kwargs["event_pk"]})


class DiscussionUpdateView(DiscussionOwnerMixin, UpdateView):
    form_class = DiscussionForm
    template_name = "Events/discussion_form.html"


class DiscussionDeleteView(DiscussionOwnerMixin, DeleteView):
    template_name = "Events/discussion_confirm_delete.html"


class EventMeetingView(DetailView):
    model = Evenements
    template_name = "Events/meeting.html"
    context_object_name = "event"

    def get_queryset(self):
        return (
            super().get_queryset().filter(type_evenement="online").exclude(room_name="")
        )


class MeetingTokenView(LoginRequiredMixin, View):
    http_method_names: ClassVar = ["post"]

    def post(self, request: HttpRequest, pk):
        event = get_object_or_404(
            Evenements.objects.filter(type_evenement="online").exclude(room_name=""),
            pk=pk,
        )
        is_participant = event.participants.filter(pk=request.user.pk).exists()
        is_organizer_board_member = ClubsMembersBoard.objects.filter(
            club_id=event.club_id,
            member_id=request.user.pk,
        ).exists()
        if not (
            request.user.is_superuser
            or is_participant
            or is_organizer_board_member
        ):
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

