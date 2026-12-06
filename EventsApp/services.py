from asgiref.sync import async_to_sync
from django.conf import settings
from django.urls import reverse


LIVEKIT_CONFIGURATION_ERROR = (
    "La configuration LiveKit est requise pour créer un événement en ligne."
)


def provision_event_room(event, request):
    if event.type_evenement != "online":
        if event.online_link is not None:
            event.online_link = None
            event.save(update_fields=["online_link"])
        return

    meeting_link = request.build_absolute_uri(
        reverse("events:meeting", kwargs={"pk": event.pk})
    )
    if event.room_name:
        if event.online_link != meeting_link:
            event.online_link = meeting_link
            event.save(update_fields=["online_link"])
        return

    if not all(
        (settings.LIVEKIT_URL, settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
    ):
        raise ValueError(LIVEKIT_CONFIGURATION_ERROR)

    async_to_sync(event.create_link_event)()
    event.online_link = meeting_link
    event.save(update_fields=["room_name", "room_sid", "online_link"])
