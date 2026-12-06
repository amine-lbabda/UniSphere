from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.forms import inlineformset_factory
from django.http import HttpResponseRedirect

from .models import Clubs, ClubsMembersBoard

User = get_user_model()


class ClubForm(forms.ModelForm):
    class Meta:
        model = Clubs
        fields = (
            "name",
            "description",
            "Active",
            "field_club",
            "membership_fee",
            "free_club",
        )
        labels = {
            "field_club": "Domaine du club",
        }


class ClubAppealForm(forms.ModelForm):
    appealing_owner = forms.CharField(
        label="Message d'appel",
        max_length=5000,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 4,
                "required": True,
                "placeholder": "Expliquez pourquoi cette décision devrait être réexaminée.",
            }
        ),
    )

    class Meta:
        model = Clubs
        fields = ("appealing_owner",)


class BoardMemberForm(forms.ModelForm):
    member = forms.ModelChoiceField(
        queryset=User.objects.all(),
        label="Member",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    board_role = forms.CharField(
        label="Poste",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )

    class Meta:
        model = ClubsMembersBoard
        fields = ("member", "board_role")


ClubBoardFormSet = inlineformset_factory(
    Clubs,
    ClubsMembersBoard,
    form=BoardMemberForm,
    extra=1,
    can_delete=True,
)


def save_club_with_board(form, board_formset, user):
    is_new_club = form.instance.pk is None
    with transaction.atomic():
        club = form.save()
        board_formset.instance = club
        board_formset.save()
        if is_new_club and user is not None:
            ClubsMembersBoard.objects.update_or_create(
                club=club,
                member=user,
                defaults={"board_role": "chair"},
            )
    return club


class ClubBoardFormSetMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if "board_formset" not in context:
            data = self.request.POST if self.request.method == "POST" else None
            context["board_formset"] = ClubBoardFormSet(
                data=data,
                instance=self.object or Clubs(),
            )
        return context

    def form_valid(self, form):
        board_formset = ClubBoardFormSet(
            self.request.POST,
            instance=form.instance,
        )
        if not board_formset.is_valid():
            return self.render_to_response(
                self.get_context_data(form=form, board_formset=board_formset)
            )

        self.object = save_club_with_board(form, board_formset, self.request.user)

        return HttpResponseRedirect(self.get_success_url())
