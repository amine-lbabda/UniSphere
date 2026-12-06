from django.db.models import BooleanField, Exists, OuterRef, Q, Value

from .models import ClubMembership, Clubs, ClubsMembersBoard


def club_list_queryset(user):
    queryset = Clubs.objects.filter(Q(Active=True) | Q(status="rejected"))
    if user.is_authenticated:
        return queryset.annotate(
            can_manage=Exists(
                ClubsMembersBoard.objects.filter(
                    club_id=OuterRef("pk"),
                    member_id=user.pk,
                    board_role__iexact="chair",
                )
            ),
            user_is_board_member=Exists(
                ClubsMembersBoard.objects.filter(
                    club_id=OuterRef("pk"),
                    member_id=user.pk,
                )
            ),
            user_is_member=Exists(
                ClubMembership.objects.filter(
                    club_id=OuterRef("pk"),
                    member_id=user.pk,
                )
            ),
        )
    return queryset.annotate(
        can_manage=Value(False, output_field=BooleanField()),
        user_is_board_member=Value(False, output_field=BooleanField()),
        user_is_member=Value(False, output_field=BooleanField()),
    )


def club_update_queryset(user):
    queryset = Clubs.objects.filter(Active=True, accepted=True)
    if user.is_superuser:
        return queryset
    return queryset.filter(
        clubsmembersboard__member_id=user.pk,
        clubsmembersboard__board_role__iexact="chair",
    ).distinct()


def club_delete_queryset(user):
    queryset = Clubs.objects.filter(Q(Active=True, accepted=True) | Q(status="rejected"))
    if user.is_superuser:
        return queryset
    return queryset.filter(
        clubsmembersboard__member_id=user.pk,
        clubsmembersboard__board_role__iexact="chair",
    ).distinct()
