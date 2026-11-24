from django.urls import path

from . import views

app_name = "planner"

urlpatterns = [
    path("", views.calendar_view, name="calendar"),
    path("api/calendar/", views.calendar_feed, name="calendar_feed"),
    path("api/complete/", views.complete_api, name="complete_api"),
    path("todos/", views.TodoListView.as_view(), name="todo_list"),
    path("todos/new/", views.TodoCreateView.as_view(), name="todo_create"),
    path("todos/<int:pk>/", views.TodoUpdateView.as_view(), name="todo_update"),
    path("todos/<int:pk>/delete/", views.TodoDeleteView.as_view(), name="todo_delete"),
    path("todos/<int:pk>/status/", views.todo_set_status, name="todo_set_status"),
    path("events/new/", views.EventCreateView.as_view(), name="event_create"),
    path("events/<int:pk>/", views.EventUpdateView.as_view(), name="event_update"),
    path("events/<int:pk>/delete/", views.EventDeleteView.as_view(), name="event_delete"),
    path("meetings/", views.MeetingListView.as_view(), name="meeting_list"),
    path("meetings/new/", views.meeting_create, name="meeting_create"),
    path("meetings/<int:pk>/", views.MeetingDetailView.as_view(), name="meeting_detail"),
    path("meetings/<int:pk>/extract/", views.meeting_extract, name="meeting_extract"),
    path("meetings/<int:pk>/confirm/", views.meeting_confirm, name="meeting_confirm"),
    path("meetings/<int:pk>/delete/", views.MeetingDeleteView.as_view(), name="meeting_delete"),
]
