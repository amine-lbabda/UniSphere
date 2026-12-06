from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ClubsApp.forms import ClubBoardFormSet, ClubForm, save_club_with_board
from ClubsApp.models import Clubs
from EventsApp.models import Discussions, Evenements
from EventsApp.services import provision_event_room

from .roles import admin_required

User = get_user_model()


class ConsoleEventForm(forms.ModelForm):
    participants = forms.ModelMultipleChoiceField(
        queryset=User.objects.order_by("username"),
        required=False,
        widget=forms.SelectMultiple(attrs={"size": 8}),
    )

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
            "participants",
        )
        widgets = {
            "start_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "end_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "latitude": forms.NumberInput(attrs={"step": "any", "min": -90, "max": 90}),
            "longitude": forms.NumberInput(
                attrs={"step": "any", "min": -180, "max": 180}
            ),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["club"].queryset = Clubs.objects.order_by("name")
        for field in self.fields.values():
            css_class = (
                "form-check-input"
                if isinstance(field.widget, forms.CheckboxInput)
                else "form-control"
            )
            field.widget.attrs["class"] = css_class


class ConsoleDiscussionForm(forms.ModelForm):
    class Meta:
        model = Discussions
        fields = ("event", "parent", "body")
        widgets = {"body": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["event"].queryset = Evenements.objects.order_by("-start_date", "title")
        event_id = (
            self.data.get(self.add_prefix("event"))
            or self.initial.get("event")
            or self.instance.event_id
        )
        try:
            event_id = int(event_id) if event_id else None
        except (TypeError, ValueError):
            event_id = None
        parents = Discussions.objects.filter(parent__isnull=True)
        if event_id:
            parents = parents.filter(event_id=event_id)
        else:
            parents = parents.none()
        if self.instance.pk:
            parents = parents.exclude(pk=self.instance.pk)
        self.fields["parent"].queryset = parents.order_by("-created_at")
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


@login_required
@admin_required
def admin_clubs(request):
    queryset = Clubs.objects.annotate(
        event_count=Count("events", distinct=True),
        board_count=Count("clubsmembersboard", distinct=True),
    ).order_by("name")
    q = (request.GET.get("q") or "").strip()
    status = request.GET.get("status", "")
    if q:
        queryset = queryset.filter(
            Q(name__icontains=q)
            | Q(description__icontains=q)
            | Q(field_club__icontains=q)
        )
    if status in dict(Clubs._meta.get_field("status").choices):
        queryset = queryset.filter(status=status)
    page_obj = Paginator(queryset, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "courses/admin/clubs.html",
        {
            "page_obj": page_obj,
            "clubs": page_obj.object_list,
            "q": q,
            "status": status,
            "status_choices": Clubs._meta.get_field("status").choices,
            "total": queryset.count(),
            "pending_count": Clubs.objects.filter(status="pending").count(),
        },
    )


@login_required
@admin_required
def admin_club_form(request, pk=None):
    club = get_object_or_404(Clubs, pk=pk) if pk is not None else None
    data = request.POST if request.method == "POST" else None
    form = ClubForm(data, instance=club)
    board_formset = ClubBoardFormSet(
        data,
        instance=club or Clubs(),
        prefix="board",
    )
    for field in form.fields.values():
        field.widget.attrs["class"] = (
            "form-check-input"
            if isinstance(field.widget, forms.CheckboxInput)
            else "form-control"
        )
    for board_form in board_formset:
        board_form.fields["member"].widget.attrs["class"] = "form-control"
        board_form.fields["board_role"].widget.attrs["class"] = "form-control"
    if request.method == "POST" and form.is_valid() and board_formset.is_valid():
        with transaction.atomic():
            saved_club = save_club_with_board(form, board_formset, None)
        messages.success(
            request,
            f"Le club « {saved_club.name} » a été enregistré.",
        )
        return redirect("courses:admin_clubs")
    return render(
        request,
        "courses/admin/activity_club_form.html",
        {
            "form": form,
            "board_formset": board_formset,
            "club": club,
            "title": "Modifier le club" if club else "Créer un club",
        },
    )


@login_required
@admin_required
@require_POST
def admin_club_status(request, pk):
    club = get_object_or_404(Clubs, pk=pk)
    status = request.POST.get("status")
    valid_statuses = {"pending", "accepted", "rejected"}
    if status not in valid_statuses:
        messages.error(request, "Statut de club invalide.")
        return redirect("courses:admin_clubs")

    reason = (request.POST.get("reasons_not_accepted") or "").strip()
    if status == "rejected" and not reason:
        messages.error(request, "Un motif est obligatoire pour rejeter un club.")
        return redirect("courses:admin_clubs")

    club.status = status
    club.accepted = status == "accepted"
    club.Active = status != "rejected"
    club.reasons_not_accepted = reason if status == "rejected" else ""
    club.save()
    messages.success(
        request,
        f"Le club « {club.name} » est maintenant "
        f"{club.get_status_display().lower()}.",
    )
    return redirect("courses:admin_clubs")


@login_required
@admin_required
@require_POST
def admin_club_delete(request, pk):
    club = get_object_or_404(Clubs, pk=pk)
    name = club.name
    try:
        club.delete()
    except ProtectedError:
        messages.error(
            request,
            f"Le club « {name} » ne peut pas être supprimé tant qu’il possède des événements.",
        )
    else:
        messages.success(request, f"Le club « {name} » a été supprimé.")
    return redirect("courses:admin_clubs")


@login_required
@admin_required
def admin_events(request):
    queryset = Evenements.objects.select_related("club").annotate(
        participant_count=Count("participants", distinct=True)
    ).order_by("-start_date", "title")
    q = (request.GET.get("q") or "").strip()
    if q:
        queryset = queryset.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(club__name__icontains=q)
        )
    page_obj = Paginator(queryset, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "courses/admin/events.html",
        {
            "events": page_obj.object_list,
            "page_obj": page_obj,
            "q": q,
            "total": queryset.count(),
        },
    )


@login_required
@admin_required
def admin_event_form(request, pk=None):
    event = get_object_or_404(Evenements, pk=pk) if pk is not None else None
    form = ConsoleEventForm(
        request.POST if request.method == "POST" else None,
        instance=event,
    )
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved_event = form.save()
                provision_event_room(saved_event, request)
        except ValueError as error:
            form.add_error(None, str(error))
        else:
            messages.success(
                request,
                f"L’événement « {saved_event.title} » a été enregistré.",
            )
            return redirect("courses:admin_events")
    return render(
        request,
        "courses/admin/activity_event_form.html",
        {
            "form": form,
            "event": event,
            "title": "Modifier l’événement" if event else "Créer un événement",
        },
    )


@login_required
@admin_required
@require_POST
def admin_event_delete(request, pk):
    event = get_object_or_404(Evenements, pk=pk)
    title = event.title
    event.delete()
    messages.success(
        request,
        f"L’événement « {title} » et ses discussions ont été supprimés.",
    )
    return redirect("courses:admin_events")


@login_required
@admin_required
def admin_discussions(request):
    queryset = Discussions.objects.select_related(
        "event", "event__club", "author", "parent"
    ).order_by("-created_at")
    q = (request.GET.get("q") or "").strip()
    if q:
        queryset = queryset.filter(
            Q(body__icontains=q)
            | Q(event__title__icontains=q)
            | Q(author__username__icontains=q)
            | Q(author__first_name__icontains=q)
            | Q(author__last_name__icontains=q)
        )
    page_obj = Paginator(queryset, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "courses/admin/discussions.html",
        {
            "discussions": page_obj.object_list,
            "page_obj": page_obj,
            "q": q,
            "total": queryset.count(),
        },
    )


@login_required
@admin_required
def admin_discussion_form(request, pk=None):
    discussion = get_object_or_404(Discussions, pk=pk) if pk is not None else None
    form = ConsoleDiscussionForm(
        request.POST if request.method == "POST" else None,
        instance=discussion,
    )
    if request.method == "POST" and form.is_valid():
        saved_discussion = form.save(commit=False)
        if discussion is None:
            saved_discussion.author = request.user
        saved_discussion.save()
        messages.success(request, "La discussion a été enregistrée.")
        return redirect("courses:admin_discussions")
    return render(
        request,
        "courses/admin/activity_discussion_form.html",
        {
            "form": form,
            "discussion": discussion,
            "title": "Modifier la discussion" if discussion else "Créer une discussion",
        },
    )


@login_required
@admin_required
@require_POST
def admin_discussion_delete(request, pk):
    discussion = get_object_or_404(Discussions, pk=pk)
    discussion.delete()
    messages.success(request, "La discussion et ses réponses ont été supprimées.")
    return redirect("courses:admin_discussions")
