from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.db.models import BooleanField, Exists, OuterRef, Q, Value
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import *


class ClubsViewList(ListView):
    model = Clubs
    template_name = "clubs/list.html"
    context_object_name = "clubs"

    def get_queryset(self):
        queryset = super().get_queryset().filter(Q(Active=True) | Q(status="rejected"))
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

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("appeal_form", ClubAppealForm())
        return context


class AcceptedClubAccessMixin:
    def get_queryset(self):
        queryset = super().get_queryset().filter(Active=True, accepted=True)
        if self.request.user.is_superuser:
            return queryset
        return queryset.filter(
            clubsmembersboard__member_id=self.request.user.pk,
            clubsmembersboard__board_role__iexact="chair",
        ).distinct()


class ClubOwnerOrAdminMixin:
    def get_queryset(self):
        queryset = super().get_queryset().filter(
            Q(Active=True, accepted=True) | Q(status="rejected")
        )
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


class ClubsDeleteView(LoginRequiredMixin, ClubOwnerOrAdminMixin, DeleteView):
    model = Clubs
    template_name = "clubs/confirm_delete.html"
    context_object_name = "club"
    success_url = reverse_lazy("clubs:liste")


class ClubAppealView(LoginRequiredMixin, View):
    def post(self, request, pk):
        club = get_object_or_404(
            Clubs.objects.filter(status="rejected").filter(
                Exists(
                    ClubsMembersBoard.objects.filter(
                        club_id=OuterRef("pk"),
                        member_id=request.user.pk,
                        board_role__iexact="chair",
                    )
                )
            ),
            pk=pk,
        )
        form = ClubAppealForm(request.POST, instance=club)
        if not form.is_valid():
            list_view = ClubsViewList()
            list_view.setup(request)
            context = list_view.get_context_data(
                object_list=list_view.get_queryset(),
                appeal_form=form,
                appeal_club_id=club.pk,
            )
            return render(request, list_view.template_name, context)

        club = form.save(commit=False)
        club.status = "pending"
        club.accepted = False
        club.Active = True
        club.save()
        messages.success(
            request,
            f"Your appeal for {club.name} has been submitted for review.",
        )
        return redirect("clubs:liste")
