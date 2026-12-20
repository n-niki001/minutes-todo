"""画面ごとの処理。urls.py からは planner.views の名前だけを使えるよう、ここでまとめて読み込む。"""
from .accounts import SignupView
from .calendar import CalendarView, calendar_feed, past_items
from .complete import complete_api
from .events import EventCreateView, EventDeleteView, EventUpdateView, event_copy
from .meetings import (
    MeetingDeleteView,
    MeetingDetailView,
    MeetingListView,
    meeting_confirm,
    meeting_create,
    meeting_extract,
)
from .teams import team_create, team_join, team_leave, team_list
from .todos import TodoCreateView, TodoDeleteView, TodoListView, TodoUpdateView, todo_copy, todo_set_status

__all__ = [
    "CalendarView", "EventCreateView", "EventDeleteView", "EventUpdateView", "MeetingDeleteView",
    "MeetingDetailView", "MeetingListView", "SignupView", "TodoCreateView", "TodoDeleteView", "TodoListView",
    "TodoUpdateView", "calendar_feed", "complete_api", "event_copy", "meeting_confirm", "meeting_create", "meeting_extract",
    "past_items", "team_create", "team_join", "team_leave", "team_list", "todo_copy", "todo_set_status",
]
