"""予定・ToDo のコピー（編集画面のボタンと、カレンダーの Ctrl＋ドラッグ）のテスト。"""
from datetime import date, datetime, time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import Event, Meeting, Team, Todo
from .common import TUESDAY

DAY_MS = 24 * 60 * 60 * 1000
HOUR_MS = 60 * 60 * 1000


class CopyTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("me", password="pass-for-test")
        self.other = User.objects.create_user("other", password="pass-for-test")
        self.client.force_login(self.me)
        self.start = timezone.make_aware(datetime(2026, 11, 10, 10, 0))
        self.event = Event.objects.create(title="定例", start=self.start, end=self.start.replace(hour=11),
                                          memo="会議室A", owner=self.me)

    def test_edit_page_links_to_copy_form_with_values(self):
        res = self.client.get(reverse("planner:event_update", args=[self.event.pk]))
        copy_url = f"{reverse('planner:event_create')}?copy={self.event.pk}"
        self.assertContains(res, copy_url)
        res = self.client.get(copy_url)
        self.assertContains(res, "予定をコピーして追加")
        initial = res.context["form"].initial
        self.assertEqual((initial["title"], initial["memo"], initial["start"]), ("定例", "会議室A", self.start))

    def test_todo_copy_form_resets_status_and_meeting(self):
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="x", owner=self.me)
        todo = Todo.objects.create(title="資料を作る", status=Todo.Status.DONE, due_date=TUESDAY, meeting=meeting,
                                   owner=self.me)
        res = self.client.get(reverse("planner:todo_create"), {"copy": todo.pk})
        self.assertEqual(res.context["form"].initial["status"], Todo.Status.TODO)
        self.client.post(f"{reverse('planner:todo_create')}?copy={todo.pk}",
                         {"title": "資料を作る", "status": "todo", "due_date": "2026-12-10"})
        copy = Todo.objects.exclude(pk=todo.pk).get()
        self.assertEqual((copy.due_date, copy.meeting, copy.owner), (date(2026, 12, 10), None, self.me))

    def test_cannot_copy_others_private_items(self):
        theirs = Event.objects.create(title="他人の", start=self.start, owner=self.other)
        self.assertEqual(self.client.get(reverse("planner:event_create"), {"copy": theirs.pk}).status_code, 404)
        self.assertEqual(self.client.post(reverse("planner:event_copy", args=[theirs.pk]), {"days": "1"}).status_code,
                         404)

    def test_drag_copies_event_keeping_length(self):
        res = self.client.post(reverse("planner:event_copy", args=[self.event.pk]),
                               {"days": "7", "milliseconds": str(2 * HOUR_MS)})
        self.assertEqual(res.json()["date"], "2026-11-17")
        copy = Event.objects.exclude(pk=self.event.pk).get()
        self.assertEqual(timezone.localtime(copy.start), timezone.localtime(self.start.replace(day=17, hour=12)))
        self.assertEqual(copy.end - copy.start, self.event.end - self.event.start)
        self.event.refresh_from_db()
        self.assertEqual(self.event.start, self.start)

    def test_drag_copies_todo_by_days_only(self):
        todo = Todo.objects.create(title="報告書", due_date=TUESDAY, status=Todo.Status.DOING, owner=self.me)
        self.client.post(reverse("planner:todo_copy", args=[todo.pk]), {"days": "3", "milliseconds": str(DAY_MS)})
        copy = Todo.objects.exclude(pk=todo.pk).get()
        self.assertEqual((copy.due_date, copy.status), (date(2026, 11, 13), Todo.Status.TODO))

    def test_copy_of_shared_item_keeps_team_only_for_members(self):
        team = Team.objects.create(name="営業部")
        team.members.add(self.other)
        shared = Event.objects.create(title="共有の", start=self.start, owner=self.other, team=team)
        # 自分がメンバーでないチームのものは見えないので、まず自分も入れてからコピーする
        team.members.add(self.me)
        self.client.post(reverse("planner:event_copy", args=[shared.pk]), {"days": "1"})
        copy = Event.objects.get(title="共有の", owner=self.me)
        self.assertEqual(copy.team, team)
        self.assertIsNone(shared.copy_for(User.objects.create_user("outsider")).team)

    def test_bad_drag_values_are_rejected(self):
        res = self.client.post(reverse("planner:event_copy", args=[self.event.pk]), {"days": "x"})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Event.objects.count(), 1)


class PastItemsTests(TestCase):
    """カレンダーの「過去の予定から追加」（一覧の API と、日付を指定したコピー）のテスト。"""

    def setUp(self):
        self.me = User.objects.create_user("me", password="pass-for-test")
        self.other = User.objects.create_user("other", password="pass-for-test")
        self.client.force_login(self.me)
        today = timezone.localdate()
        self.past = timezone.make_aware(datetime.combine(today - timedelta(days=7), time(10, 0)))
        self.event = Event.objects.create(title="定例", start=self.past, owner=self.me)
        self.todo = Todo.objects.create(title="報告書", due_date=today - timedelta(days=1), owner=self.me)
        Event.objects.create(title="来週の会議", start=self.past + timedelta(days=30), owner=self.me)
        Event.objects.create(title="他人の予定", start=self.past, owner=self.other)

    def titles(self, **params):
        return [item["title"] for item in self.client.get(reverse("planner:past_items"), params).json()["items"]]

    def test_lists_own_past_items_newest_first(self):
        self.assertEqual(self.titles(), ["報告書", "定例"])

    def test_same_name_is_listed_once_as_newest(self):
        Event.objects.create(title="定例", start=self.past - timedelta(days=7), owner=self.me)
        items = self.client.get(reverse("planner:past_items")).json()["items"]
        same = [item for item in items if item["title"] == "定例"]
        self.assertEqual([item["date"] for item in same], [self.past.date().isoformat()])

    def test_filters_by_name(self):
        self.assertEqual(self.titles(q="定"), ["定例"])

    def test_copy_event_to_date_keeps_time(self):
        res = self.client.post(reverse("planner:event_copy", args=[self.event.pk]), {"date": "2026-12-24"})
        self.assertEqual(res.json()["date"], "2026-12-24")
        copy = Event.objects.get(title="定例", start__date__gt=self.past.date())
        self.assertEqual(timezone.localtime(copy.start).replace(tzinfo=None), datetime(2026, 12, 24, 10, 0))

    def test_copy_todo_to_date(self):
        self.client.post(reverse("planner:todo_copy", args=[self.todo.pk]), {"date": "2026-12-24"})
        self.assertTrue(Todo.objects.filter(title="報告書", due_date=date(2026, 12, 24)).exists())

    def test_bad_date_is_rejected(self):
        res = self.client.post(reverse("planner:todo_copy", args=[self.todo.pk]), {"date": "x"})
        self.assertEqual(res.status_code, 400)
