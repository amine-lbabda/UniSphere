from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib import messages
from django.db.models import BooleanField, Exists, OuterRef, Q, Value
from django.http import (
    HttpRequest,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect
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

from ClubsApp.models import ClubsMembersBoard

from .forms import *


class ClubChairEventAccessMixin:
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.is_superuser:
            return queryset
        return queryset.filter(
            club__clubsmembersboard__member_id=self.request.user.pk,
            club__clubsmembersboard__board_role__iexact="chair",
        ).distinct()


class ClubChairRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_superuser or ClubsMembersBoard.objects.filter(
            member_id=self.request.user.pk,
            board_role__iexact="chair",
        ).exists()


class EventsCreateView(
    LoginRequiredMixin,
    ClubChairRequiredMixin,
    ClubChairEventAccessMixin,
    EventParticipantFormSetMixin,
    CreateView,
):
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

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.is_authenticated:
            can_manage = (
                Value(True, output_field=BooleanField())
                if self.request.user.is_superuser
                else Exists(
                    ClubsMembersBoard.objects.filter(
                        club_id=OuterRef("club_id"),
                        member_id=self.request.user.pk,
                        board_role__iexact="chair",
                    )
                )
            )
            return queryset.annotate(
                user_enrolled=Exists(
                    Evenements.objects.filter(
                        pk=OuterRef("pk"),
                        participants__pk=self.request.user.pk,
                    )
                ),
                can_manage=can_manage,
            )
        return queryset.annotate(
            user_enrolled=Value(False, output_field=BooleanField()),
            can_manage=Value(False, output_field=BooleanField()),
        )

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
        if event.paid_event:
            messages.warning(
                request,
                "L'inscription à cet événement payant n'est pas encore disponible.",
            )
        else:
            event.participants.add(request.user)
            messages.success(request, "Vous êtes inscrit à cet événement.")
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

