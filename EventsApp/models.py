from django.core.exceptions import ValidationError
from django.core.validators import MinLengthValidator
from django.db import models
from django.utils import timezone
from livekit import api
from livekit.api import CreateRoomRequest
from django.http import Http404
# Create your models here.


class Evenements(models.Model):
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
    limit_participants_online = models.IntegerField(default=1)
    room_name = models.CharField(max_length=100,default="")
    room_sid = models.CharField(max_length=100,default="")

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
                max_participants=self.limit_participants_online,
            )
            try:
                room = await lkapi.room.create_room(room_req)
                self.room_name = room.name
                self.room_sid = room.sid
                return room
            except api.ServerError as e:
                print(e.code, e.message)
                raise ValueError("Error in creation of the room !")
