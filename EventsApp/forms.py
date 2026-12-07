import typing

from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.forms import formset_factory
from django.http import HttpResponseRedirect

from ClubsApp.models import Clubs

from .models import Discussions, Evenements

User = get_user_model()


class EventsForm(forms.ModelForm):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user and not user.is_superuser:
            self.fields["club"].queryset = Clubs.objects.filter(
                clubsmembersboard__member=user,
                clubsmembersboard__board_role__iexact="chair",
            ).distinct()

    class Meta:
        model = Evenements
        fields = (
            "club",
            "title",
            "description",
            "start_date",
            "end_date",
            "type_evenement",
            "latitude",
            "longitude",
            "paid_event",
            "price_participation",
            "nbr_participants",
        )
        widgets: typing.ClassVar = {
            "start_date": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date", "class": "form-control"},
            ),
            "end_date": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date", "class": "form-control"},
            ),
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
        }


class DiscussionForm(forms.ModelForm):
    class Meta:
        model = Discussions
        fields = ("body",)
        widgets = {
            "body": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Écrivez votre message…",
                }
            )
        }


class EventParticipantForm(forms.Form):
    participant = forms.ModelChoiceField(
        queryset=User.objects.all(),
        label="Participant",
        widget=forms.Select(attrs={"class": "form-select"}),
    )


EventParticipantFormSet = formset_factory(
    EventParticipantForm,
    extra=1,
    can_delete=True,
)


def save_event_with_participants(form, participant_formset):
    with transaction.atomic():
        event = form.save()
        event.participants.set(
            participant_form.cleaned_data["participant"]
            for participant_form in participant_formset
            if participant_form.cleaned_data.get("participant")
            and not participant_form.cleaned_data.get("DELETE", False)
        )
    return event


class EventParticipantFormSetMixin:
    object: Evenements | None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if "participant_formset" not in context:
            data = self.request.POST if self.request.method == "POST" else None
            initial = []
            if self.object and self.object.pk:
                initial = [
                    {"participant": participant.pk}
                    for participant in self.object.participants.all()
                ]
            context["participant_formset"] = EventParticipantFormSet(
                data=data,
                initial=initial,
                prefix="participants",
            )
        return context

    def form_valid(self, form):
        participant_formset = EventParticipantFormSet(
            self.request.POST,
            prefix="participants",
        )
        if not participant_formset.is_valid():
            return self.render_to_response(
                self.get_context_data(
                    form=form,
                    participant_formset=participant_formset,
                )
            )

        self.object = save_event_with_participants(form, participant_formset)

        return HttpResponseRedirect(self.get_success_url())
