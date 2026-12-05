from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import BooleanField, Exists, OuterRef, Value
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import *


class ClubsViewList(ListView):
    model = Clubs
    template_name = "clubs/list.html"
    context_object_name = "clubs"

    def get_queryset(self):
        queryset = super().get_queryset().filter(Active=True)
        if self.request.user.is_authenticated:
            return queryset.annotate(
                can_manage=Exists(
                    ClubsMembersBoard.objects.filter(
                        club_id=OuterRef("pk"),
                        member_id=self.request.user.pk,
                        board_role__iexact="chair",
                    )
                )
            )
        return queryset.annotate(
            can_manage=Value(False, output_field=BooleanField())
        )


class AcceptedClubAccessMixin:
    def get_queryset(self):
        queryset = super().get_queryset().filter(Active=True, accepted=True)
        if self.request.user.is_superuser:
            return queryset
        return queryset.filter(
            clubsmembersboard__member_id=self.request.user.pk,
            clubsmembersboard__board_role__iexact="chair",
        ).distinct()


class ClubsCreateView(LoginRequiredMixin, ClubBoardFormSetMixin, CreateView):
    model = Clubs
    template_name = "clubs/form.html"
    form_class = ClubForm
    success_url = reverse_lazy("clubs:liste")


class ClubsUpdateView(
    LoginRequiredMixin,
    AcceptedClubAccessMixin,
    ClubBoardFormSetMixin,
    UpdateView,
):
    model = Clubs
    form_class = ClubForm
    template_name = "clubs/form.html"
    context_object_name = "club"
    success_url = reverse_lazy("clubs:liste")


class ClubsDeleteView(LoginRequiredMixin, AcceptedClubAccessMixin, DeleteView):
    model = Clubs
    template_name = "clubs/confirm_delete.html"
    context_object_name = "club"
    success_url = reverse_lazy("clubs:liste")
