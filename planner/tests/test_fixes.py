"""調査で見つかった不具合（存在しない日付・戻り先・議事録の削除）が再発しないことを確かめるテスト。"""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from ..forms import EventForm
from ..models import Meeting, Team, Todo
from .common import TUESDAY

IMPOSSIBLE_DATE = "2026-02-30"


class FixTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("me", password="pass-for-test")
        self.client.force_login(self.me)
        self.todo = Todo.objects.create(title="資料", due_date=TUESDAY, owner=self.me)

    def test_impossible_dates_do_not_crash(self):
        self.assertEqual(self.client.get(reverse("planner:todo_create"), {"date": IMPOSSIBLE_DATE}).status_code, 200)
        self.assertEqual(self.client.get(reverse("planner:event_create"), {"date": IMPOSSIBLE_DATE}).status_code, 200)
        feed = self.client.get(reverse("planner:calendar_feed"), {"start": IMPOSSIBLE_DATE, "end": "2026-03-01"})
        self.assertEqual(feed.status_code, 200)
        copy = self.client.post(reverse("planner:todo_copy", args=[self.todo.pk]), {"date": IMPOSSIBLE_DATE})
        self.assertEqual(copy.status_code, 400)

    def test_status_change_does_not_redirect_to_other_sites(self):
        url = reverse("planner:todo_set_status", args=[self.todo.pk])
        res = self.client.post(url, {"status": "doing", "next": "https://example.com/"})
        self.assertEqual(res["Location"], reverse("planner:todo_list"))
        res = self.client.post(url, {"status": "doing", "next": "/todos/?status=all"})
        self.assertEqual(res["Location"], "/todos/?status=all")

    def test_deleting_meeting_keeps_teammates_todos(self):
        mate = User.objects.create_user("mate")
        team = Team.objects.create(name="営業部")
        team.members.add(self.me, mate)
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="x", owner=self.me, team=team)
        theirs = Todo.objects.create(title="見積", meeting=meeting, owner=mate, team=team)
        self.client.post(reverse("planner:meeting_delete", args=[meeting.pk]))
        theirs.refresh_from_db()
        self.assertIsNone(theirs.meeting)

    def test_event_end_before_start_is_rejected(self):
        form = EventForm({"title": "会議", "start": "2026-11-10T10:00", "end": "2026-11-10T09:00"}, user=self.me)
        self.assertIn("end", form.errors)
