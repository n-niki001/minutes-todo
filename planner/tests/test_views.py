"""画面（カレンダー・ToDo・議事録・AI 抽出）のテスト。"""
from datetime import date
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..ai import AIError, Candidate, ExtractResult
from ..models import Event, ExtractionFeedback, Meeting, Todo
from .common import TUESDAY


@override_settings(GEMINI_API_KEY="dummy", MINUTESGPT_WEIGHTS=Path("does-not-exist") / "minutesgpt.pt")
class ViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("me", password="pass-for-test")
        self.client.force_login(self.user)

    def test_login_required(self):
        self.client.logout()
        res = self.client.get(reverse("planner:calendar"))
        self.assertEqual(res.status_code, 302)
        self.assertIn(reverse("login"), res["Location"])

    def test_pages_render(self):
        m = Meeting.objects.create(title="定例", held_on=TUESDAY, body="本文", owner=self.user)
        t = Todo.objects.create(title="資料を作る", due_date=TUESDAY, meeting=m, owner=self.user)
        e = Event.objects.create(title="打ち合わせ", start="2026-11-10T10:00+09:00", owner=self.user)
        for name, args in [("calendar", []), ("todo_list", []), ("todo_create", []), ("todo_update", [t.pk]),
                           ("event_create", []), ("event_update", [e.pk]), ("meeting_list", []),
                           ("meeting_create", []), ("meeting_detail", [m.pk]), ("meeting_confirm", [m.pk])]:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"planner:{name}", args=args)).status_code, 200)

    def test_calendar_feed(self):
        Todo.objects.create(title="資料を作る", due_date=TUESDAY, owner=self.user)
        Todo.objects.create(title="期限なし", owner=self.user)
        Event.objects.create(title="打ち合わせ", start="2026-11-10T10:00+09:00", owner=self.user)
        res = self.client.get(reverse("planner:calendar_feed"), {"start": "2026-11-01T00:00:00+09:00",
                                                                  "end": "2026-12-01T00:00:00+09:00"})
        titles = [i["title"] for i in res.json()]
        self.assertEqual(len(titles), 2)
        self.assertTrue(any("資料を作る" in t for t in titles))
        self.assertIn("打ち合わせ", titles)

    @mock.patch("planner.views.meetings.ai.extract")
    def test_meeting_extract_and_confirm(self, extract):
        extract.return_value = ExtractResult("要約です", [
            Candidate("チラシを作成する", "佐藤", "来週金曜", date(2026, 11, 20)),
        ], "テスト AI")
        res = self.client.post(reverse("planner:meeting_create"), {
            "title": "定例", "held_on": "2026-11-10", "body": "・チラシは佐藤さんが来週金曜まで", "engine": "gemini",
        })
        meeting = Meeting.objects.get()
        self.assertRedirects(res, reverse("planner:meeting_confirm", args=[meeting.pk]))
        self.assertEqual(meeting.summary, "要約です")

        res = self.client.get(res["Location"])
        self.assertContains(res, "チラシを作成する")

        res = self.client.post(reverse("planner:meeting_confirm", args=[meeting.pk]), {
            "form-TOTAL_FORMS": "2", "form-INITIAL_FORMS": "1",
            "form-0-keep": "on", "form-0-title": "チラシを作成する", "form-0-assignee": "佐藤",
            "form-0-due_text": "来週金曜", "form-0-due_date": "2026-11-20",
            "form-1-keep": "on", "form-1-title": "会議室を予約する", "form-1-assignee": "",
            "form-1-due_text": "", "form-1-due_date": "",
            "event-TOTAL_FORMS": "2", "event-INITIAL_FORMS": "2",
            "event-0-keep": "on", "event-0-title": "次回定例", "event-0-when_text": "来週火曜10時から",
            "event-0-start": "2026-11-17T10:00", "event-0-end": "",
            # チェックを外した予定は日時が空でも登録しない
            "event-1-title": "飲み会", "event-1-when_text": "", "event-1-start": "", "event-1-end": "",
        })
        self.assertRedirects(res, reverse("planner:meeting_detail", args=[meeting.pk]))
        self.assertEqual(sorted(meeting.todos.values_list("title", flat=True)), ["チラシを作成する", "会議室を予約する"])
        event = Event.objects.get()
        self.assertEqual(event.title, "次回定例")
        self.assertEqual(timezone.localtime(event.start).hour, 10)
        # AI の答えと、人が直して登録した結果の組が残る（チェックを外した予定は入らない）
        fb = ExtractionFeedback.objects.get()
        self.assertEqual(fb.engine, "gemini")
        self.assertEqual([t["title"] for t in fb.ai_tasks], ["チラシを作成する"])
        self.assertEqual([t["title"] for t in fb.final_tasks], ["チラシを作成する", "会議室を予約する"])
        self.assertEqual(fb.final_events, [{"title": "次回定例", "when_text": "来週火曜10時から"}])

    def test_manual_confirm_without_ai_saves_no_feedback(self):
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="本文", owner=self.user)
        self.client.post(reverse("planner:meeting_confirm", args=[meeting.pk]), {
            "form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "0",
            "form-0-keep": "on", "form-0-title": "資料を作る",
            "event-TOTAL_FORMS": "0", "event-INITIAL_FORMS": "0",
        })
        self.assertEqual(Todo.objects.count(), 1)
        self.assertFalse(ExtractionFeedback.objects.exists())

    def test_confirm_requires_start_for_kept_event(self):
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="本文", owner=self.user)
        res = self.client.post(reverse("planner:meeting_confirm", args=[meeting.pk]), {
            "form-TOTAL_FORMS": "0", "form-INITIAL_FORMS": "0",
            "event-TOTAL_FORMS": "1", "event-INITIAL_FORMS": "1",
            "event-0-keep": "on", "event-0-title": "顔合わせ", "event-0-start": "",
        })
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "開始日時を入れてください。")
        self.assertFalse(Event.objects.exists())

    @mock.patch("planner.views.meetings.ai.extract", side_effect=AIError("接続できません"))
    def test_extract_failure_falls_back_to_manual(self, _):
        res = self.client.post(reverse("planner:meeting_create"), {
            "title": "定例", "held_on": "2026-11-10", "body": "本文", "engine": "gemini",
        }, follow=True)
        self.assertContains(res, "手入力で登録できます")
        # タイトル空欄で AI も失敗したときは、仮のタイトルが残る
        self.client.post(reverse("planner:meeting_create"), {
            "title": "", "held_on": "2026-11-10", "body": "本文", "engine": "gemini",
        })
        self.assertTrue(Meeting.objects.filter(title="2026/11/10 の会議").exists())

    @mock.patch("planner.views.meetings.ai.extract")
    def test_blank_title_uses_ai_title(self, extract):
        extract.return_value = ExtractResult("要約", [], "テスト AI", [], "展示会準備の打ち合わせ")
        self.client.post(reverse("planner:meeting_create"), {
            "title": "", "held_on": "2026-11-10", "body": "本文", "engine": "gemini",
        })
        self.client.post(reverse("planner:meeting_create"), {
            "title": "自分で付けた名前", "held_on": "2026-11-10", "body": "本文", "engine": "gemini",
        })
        self.assertEqual(sorted(Meeting.objects.values_list("title", flat=True)),
                         ["展示会準備の打ち合わせ", "自分で付けた名前"])

    def test_unavailable_engines_are_shown_disabled(self):
        with override_settings(GEMINI_API_KEY=""):
            res = self.client.get(reverse("planner:meeting_create"))
            # 選択肢としては見せるが、選べないようにして使い方を案内する
            self.assertEqual(res.context["form"].fields["engine"].choices, [])
            self.assertContains(res, "自作 LLM（minutesgpt）")
            self.assertContains(res, "Gemini（")
            self.assertContains(res, "準備ができていません", count=2)
            self.assertContains(res, "train_minutesgpt")
            self.assertContains(res, "GEMINI_API_KEY")
            # 使えない AI を送っても受け付けない
            res = self.client.post(reverse("planner:meeting_create"), {
                "title": "定例", "held_on": "2026-11-10", "body": "本文", "engine": "selfmade"})
            self.assertEqual(res.status_code, 200)
            self.assertFalse(Meeting.objects.exists())

    @mock.patch("planner.minutesgpt.extract.is_ready", return_value=True)
    def test_ready_engines_are_selectable(self, _):
        res = self.client.get(reverse("planner:meeting_create"))
        self.assertEqual([v for v, _ in res.context["form"].fields["engine"].choices], ["selfmade", "gemini"])
        self.assertNotContains(res, "準備ができていません")

    def test_set_status_returns_json_for_fetch(self):
        t = Todo.objects.create(title="資料を作る", owner=self.user)
        res = self.client.post(reverse("planner:todo_set_status", args=[t.pk]), {"status": "done"},
                               HTTP_ACCEPT="application/json")
        self.assertEqual(res.json(), {"status": "done", "label": "完了"})
        t.refresh_from_db()
        self.assertEqual(t.status, Todo.Status.DONE)

        res = self.client.post(reverse("planner:todo_set_status", args=[t.pk]), {"status": "bogus"},
                               HTTP_ACCEPT="application/json")
        self.assertEqual(res.status_code, 400)

    def test_todo_list_filters_by_status(self):
        Todo.objects.create(title="未着手のもの", owner=self.user)
        Todo.objects.create(title="進行中のもの", status=Todo.Status.DOING, owner=self.user)
        Todo.objects.create(title="完了したもの", status=Todo.Status.DONE, owner=self.user)
        cases = {
            None: ["未着手のもの", "進行中のもの"],  # 指定なしは未完了だけ
            "done": ["完了したもの"],
            "doing": ["進行中のもの"],
            "all": ["未着手のもの", "進行中のもの", "完了したもの"],
            "bogus": ["未着手のもの", "進行中のもの"],
        }
        for status, expected in cases.items():
            with self.subTest(status=status):
                params = {"status": status} if status else {}
                res = self.client.get(reverse("planner:todo_list"), params)
                self.assertEqual(sorted(t.title for t in res.context["object_list"]), sorted(expected))

    def test_todo_list_counts_by_status(self):
        Todo.objects.create(title="a", owner=self.user)
        Todo.objects.create(title="b", status=Todo.Status.DONE, owner=self.user)
        res = self.client.get(reverse("planner:todo_list"))
        self.assertEqual(res.context["counts"], {"open": 1, "all": 2})
        self.assertIn(("done", "完了", 1), res.context["status_tabs"])

    def test_complete_not_ready(self):
        with override_settings(AUTOCOMPLETE_WEIGHTS=self._missing_path()):
            data = self.client.get(reverse("planner:complete_api"), {"q": "資料"}).json()
        self.assertFalse(data["ready"])

    @staticmethod
    def _missing_path():
        from pathlib import Path
        return Path("does-not-exist") / "autocomplete.pt"
