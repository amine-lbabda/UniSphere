from django.urls import path

from .views import (
    DiscussionDeleteView,
    DiscussionUpdateView,
    EventDiscussionView,
    EventEnrollmentView,
    EventMeetingView,
    EventsCreateView,
    EventsDeleteView,
    EventsUpdateView,
    EventsViewList,
    MeetingTokenView,
)

app_name = "events"
urlpatterns = [
    path("create/", EventsCreateView.as_view(), name="create"),
    path("", EventsViewList.as_view(), name="liste"),
    path("update/<int:pk>", EventsUpdateView.as_view(), name="update"),
    path("delete/<int:pk>", EventsDeleteView.as_view(), name="delete"),
    path("enroll/<int:pk>/", EventEnrollmentView.as_view(), name="enroll"),
    path("event/<int:pk>/meeting", EventMeetingView.as_view(), name="meeting"),
    path(
        "event/<int:pk>/discussion/",
        EventDiscussionView.as_view(),
        name="discussion",
    ),
    path(
        "event/<int:event_pk>/discussion/<int:pk>/edit/",
        DiscussionUpdateView.as_view(),
        name="discussion-edit",
    ),
    path(
        "event/<int:event_pk>/discussion/<int:pk>/delete/",
        DiscussionDeleteView.as_view(),
        name="discussion-delete",
    ),
    path(
        "event/<int:pk>/token/",
        MeetingTokenView.as_view(),
        name="meeting-token",
    ),
]
