from django.urls import path

from .views import (
    CalendarView,
    EventCreateView,
    EventDeleteView,
    EventUpdateView,
    MeetingDeleteView,
    MeetingDetailView,
    MeetingListView,
    TodoCreateView,
    TodoDeleteView,
    TodoListView,
    TodoUpdateView,
    calendar_feed,
    complete_api,
    meeting_confirm,
    meeting_create,
    meeting_extract,
    todo_set_status,
)

app_name = "planner"

urlpatterns = [
    path("", CalendarView.as_view(), name="calendar"),
    path("api/calendar/", calendar_feed, name="calendar_feed"),
    path("api/complete/", complete_api, name="complete_api"),
    path("todos/", TodoListView.as_view(), name="todo_list"),
    path("todos/new/", TodoCreateView.as_view(), name="todo_create"),
    path("todos/<int:pk>/", TodoUpdateView.as_view(), name="todo_update"),
    path("todos/<int:pk>/delete/", TodoDeleteView.as_view(), name="todo_delete"),
    path("todos/<int:pk>/status/", todo_set_status, name="todo_set_status"),
    path("events/new/", EventCreateView.as_view(), name="event_create"),
    path("events/<int:pk>/", EventUpdateView.as_view(), name="event_update"),
    path("events/<int:pk>/delete/", EventDeleteView.as_view(), name="event_delete"),
    path("meetings/", MeetingListView.as_view(), name="meeting_list"),
    path("meetings/new/", meeting_create, name="meeting_create"),
    path("meetings/<int:pk>/", MeetingDetailView.as_view(), name="meeting_detail"),
    path("meetings/<int:pk>/extract/", meeting_extract, name="meeting_extract"),
    path("meetings/<int:pk>/confirm/", meeting_confirm, name="meeting_confirm"),
    path("meetings/<int:pk>/delete/", MeetingDeleteView.as_view(), name="meeting_delete"),
]
