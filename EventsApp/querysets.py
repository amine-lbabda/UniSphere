from django.db.models import BooleanField, Exists, OuterRef, Value

from ClubsApp.models import ClubsMembersBoard

from .models import Evenements


def event_list_queryset(user):
    queryset = Evenements.objects.select_related("club")
    if user.is_authenticated:
        user_enrolled = Exists(
            Evenements.objects.filter(
                pk=OuterRef("pk"),
                participants__pk=user.pk,
            )
        )
        user_is_organizer_board_member = Exists(
            ClubsMembersBoard.objects.filter(
                club_id=OuterRef("club_id"),
                member_id=user.pk,
            )
        )
        can_manage = (
            Value(True, output_field=BooleanField())
            if user.is_superuser
            else Exists(
                ClubsMembersBoard.objects.filter(
                    club_id=OuterRef("club_id"),
                    member_id=user.pk,
                    board_role__iexact="chair",
                )
            )
        )
        return queryset.annotate(
            user_enrolled=user_enrolled,
            can_manage=can_manage,
            user_is_organizer_board_member=user_is_organizer_board_member,
            can_join_meeting=(
                Value(user.is_superuser, output_field=BooleanField())
                | user_enrolled
                | user_is_organizer_board_member
            ),
        )
    return queryset.annotate(
        user_enrolled=Value(False, output_field=BooleanField()),
        can_manage=Value(False, output_field=BooleanField()),
        user_is_organizer_board_member=Value(False, output_field=BooleanField()),
        can_join_meeting=Value(False, output_field=BooleanField()),
    )
