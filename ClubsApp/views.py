from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import ClubAppealForm, ClubBoardFormSetMixin, ClubForm
from .models import ClubMembership, Clubs, ClubsMembersBoard
from .querysets import club_delete_queryset, club_list_queryset, club_update_queryset


class ClubsViewList(ListView):
    model = Clubs
    template_name = "clubs/list.html"
    context_object_name = "clubs"

    def get_queryset(self):
        return club_list_queryset(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("appeal_form", ClubAppealForm())
        return context


class ClubMembershipJoinView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        club = get_object_or_404(
            Clubs.objects.filter(
                Active=True,
                accepted=True,
                status="accepted",
            ),
            pk=pk,
        )
        is_board_member = ClubsMembersBoard.objects.filter(
            club=club,
            member=request.user,
        ).exists()

        if is_board_member:
            messages.info(request, "Vous êtes déjà membre du bureau de ce club.")
        elif not club.free_club:
            messages.warning(
                request,
                "L’adhésion à ce club payant n’est pas encore disponible.",
            )
        else:
            _, created = ClubMembership.objects.get_or_create(
                club=club,
                member=request.user,
            )
            if created:
                messages.success(request, f"Vous avez rejoint le club {club.name}.")
            else:
                messages.info(request, f"Vous êtes déjà membre du club {club.name}.")

        return redirect(f"{reverse('courses:front_home')}#clubs")


class AcceptedClubAccessMixin:
    def get_queryset(self):
        return club_update_queryset(self.request.user)


class ClubOwnerOrAdminMixin:
    def get_queryset(self):
        return club_delete_queryset(self.request.user)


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
            f"Votre appel pour le club {club.name} a été transmis pour examen.",
        )
        return redirect("clubs:liste")
