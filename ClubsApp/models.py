from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinLengthValidator
from django.db import models
# Create your models here.

CHOICES_CLUBS_STATUS = [
    ("pending", "Pending"),
    ("accepted", "Accepted"),
    ("rejected", "Rejected"),
]


class ClubsMembersBoard(models.Model):
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    club = models.ForeignKey("ClubsApp.Clubs", on_delete=models.CASCADE)
    board_role = models.CharField(max_length=100)


class Clubs(models.Model):
    name = models.CharField(
        max_length=100,
        validators=[MinLengthValidator(1, "A club name should never be empty !")],
    )
    description = models.TextField(
        max_length=100,
        validators=[MinLengthValidator(1, "A description should be provided !")],
    )
    Active = models.BooleanField(default=True)
    member_board = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through=ClubsMembersBoard
    )
    field_club = models.CharField(max_length=200, default=" ")
    membership_fee = models.FloatField(default=0)
    free_club = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    accepted = models.BooleanField(default=False)
    status = models.CharField(choices=CHOICES_CLUBS_STATUS, default="pending")
    reasons_not_accepted = models.TextField(blank=True, null=True)
    comments = models.TextField(blank=True,null=True)
    appealing_owner = models.TextField(blank=True)
    
    def clean(self):
        super().clean()
        if self.free_club and self.membership_fee != 0:
            raise ValidationError("Cannot be a free and paid membership !")
        if self.status == "rejected" and not self.reasons_not_accepted:
            raise ValidationError("Specify the reasons to reject this club")

    def save(self, *args, **kwargs):
        self._apply_club_cascade_status()
        update_fields = kwargs.get("update_fields")
        if self.status == "rejected" and update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {
                "accepted",
                "Active",
                "updated_at",
            }
        super().full_clean()
        super().save(*args, **kwargs)

    def _apply_club_cascade_status(self):
        if self.status == "rejected":
            self.accepted = False
            self.Active = False

    def __str__(self):
        return self.name


class ClubMembership(models.Model):
    club = models.ForeignKey(
        Clubs,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_memberships",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("club", "member"),
                name="unique_club_membership",
            )
        ]

    def __str__(self):
        return f"{self.member} — {self.club}"
