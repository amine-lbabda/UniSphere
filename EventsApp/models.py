from django.core.exceptions import ValidationError
from django.core.validators import MinLengthValidator
from django.db import models
from django.utils import timezone
from livekit import api
from livekit.api import CreateRoomRequest

# Create your models here.


class Evenements(models.Model):
    club = models.ForeignKey(
        "ClubsApp.Clubs",
        on_delete=models.PROTECT,
        null=True,
        related_name="events",
        verbose_name="Club organisateur",
    )
    title = models.CharField(
        max_length=40,
        verbose_name="Titre",
        validators=[
            MinLengthValidator(1, "An event should never have an empty title !")
        ],
    )
    description = models.TextField(
        max_length=100,
        verbose_name="Description",
        validators=[MinLengthValidator(1, "An event should have a description !")],
    )
    start_date = models.DateField(verbose_name="Date de début")
    end_date = models.DateField(verbose_name="Date de fin")
    type_evenement = models.CharField(
        choices=[("online", "Online"), ("onsite", "OnSite")],
        max_length=200,
        default="online",
        verbose_name="Type d'événement",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    participants = models.ManyToManyField(
        "UsersApp.Utilisateur",
        verbose_name="Participant",
    )
    paid_event = models.BooleanField(default=False)
    price_participation = models.FloatField(default=0)
    latitude = models.FloatField(default=0)
    longitude = models.FloatField(default=0)
    online_link = models.URLField(default="")
    nbr_participants = models.IntegerField(default=1)
    room_name = models.CharField(max_length=100, default="")
    room_sid = models.CharField(max_length=100, default="")

    def clean(self):
        super().clean()
        if self.start_date > self.end_date:
            raise ValidationError("The end date must be on or after the start date.")
        elif (
            self.start_date < timezone.localdate()
            or self.end_date < timezone.localdate()
        ):
            raise ValidationError("Forbidden: Cannot set an event in the past !")
        if self.paid_event and self.price_participation == 0:
            raise ValidationError("Forbidden: You must set a price !")
        if self.latitude == 0 and self.longitude == 0:
            raise ValidationError("Forbidden: You must set an event place !")
        if self.type_evenement == "online" and self.online_link == " ":
            raise ValidationError("Forbidden: You must set a meeting link")

    async def create_link_event(self):
        if self.pk is None:
            raise ValueError("Event not available !")
        ROOM_NAME = f"event-{self.pk}"
        async with api.LiveKitAPI() as lkapi:
            room_req = CreateRoomRequest(
                name=ROOM_NAME,
                empty_timeout=10 * 60,
                max_participants=self.nbr_participants,
            )
            try:
                room = await lkapi.room.create_room(room_req)
                self.room_name = room.name
                self.room_sid = room.sid
                return room
            except api.ServerError as e:
                print(e.code, e.message)
                raise ValueError("Error in creation of the room !")


class Discussions(models.Model):
    event = models.ForeignKey(
        "EventsApp.Evenements", on_delete=models.CASCADE, related_name="discussions"
    )
    author = models.ForeignKey(
        "UsersApp.Utilisateur",
        on_delete=models.SET_NULL,
        null=True,
        related_name="event_posts",
    )
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="replies"
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        if self.parent_id and self.parent.event_id != self.event_id:
            raise ValidationError(
                "A reply must belong to the same event as its parent."
            )
