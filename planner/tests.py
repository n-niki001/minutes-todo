from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .ai import AIError, Candidate, ExtractResult
from .ai.base import parse_response
from .ai.due_dates import parse_due
from .models import Event, Meeting, Todo

TUESDAY = date(2026, 11, 10)


class ParseDueTests(TestCase):
    def test_expressions(self):
        cases = {
            "来週金曜までに": date(2026, 11, 20),
            "今週金曜": date(2026, 11, 13),
            "再来週の月曜": date(2026, 11, 23),
            "11月末まで": date(2026, 11, 30),
            "来月末": date(2026, 12, 31),
            "11月20日": date(2026, 11, 20),
            "１１月２０日": date(2026, 11, 20),
            "1月15日": date(2027, 1, 15),  # 会議日より前の月日は翌年
            "12/3": date(2026, 12, 3),
            "2026/12/24": date(2026, 12, 24),
            "明日": date(2026, 11, 11),
            "金曜まで": date(2026, 11, 13),
            "火曜まで": date(2026, 11, 17),  # 当日ではなく次の火曜
            "3日以内": date(2026, 11, 13),
            "25日": date(2026, 11, 25),
            "5日": date(2026, 12, 5),
            "来週中": date(2026, 11, 20),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_due(text, TUESDAY), expected)

    def test_unknown_is_none(self):
        for text in ["", "次回会議までに", "なるべく早く", "2月30日"]:
            with self.subTest(text=text):
                self.assertIsNone(parse_due(text, TUESDAY))


class ParseResponseTests(TestCase):
    def test_converts_tasks_and_dates(self):
        text = ('{"summary": "要約", "tasks": ['
                '{"title": "チラシを作成する", "assignee": "佐藤", "due_text": "来週金曜まで"},'
                '{"title": "", "assignee": "", "due_text": ""},'
                '{"title": "予算案を確認する", "assignee": "全員", "due_text": ""}]}')
        result = parse_response(text, TUESDAY, "test")
        self.assertEqual(result.summary, "要約")
        self.assertEqual([c.title for c in result.candidates], ["チラシを作成する", "予算案を確認する"])
        self.assertEqual(result.candidates[0].due_date, date(2026, 11, 20))
        self.assertIsNone(result.candidates[1].due_date)

    def test_broken_json_raises(self):
        with self.assertRaises(AIError):
            parse_response("JSON ではない", TUESDAY, "test")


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
        m = Meeting.objects.create(title="定例", held_on=TUESDAY, body="本文")
        t = Todo.objects.create(title="資料を作る", due_date=TUESDAY, meeting=m)
        e = Event.objects.create(title="打ち合わせ", start="2026-11-10T10:00+09:00")
        for name, args in [("calendar", []), ("todo_list", []), ("todo_create", []), ("todo_update", [t.pk]),
                           ("event_create", []), ("event_update", [e.pk]), ("meeting_list", []),
                           ("meeting_create", []), ("meeting_detail", [m.pk]), ("meeting_confirm", [m.pk])]:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"planner:{name}", args=args)).status_code, 200)

    def test_calendar_feed(self):
        Todo.objects.create(title="資料を作る", due_date=TUESDAY)
        Todo.objects.create(title="期限なし")
        Event.objects.create(title="打ち合わせ", start="2026-11-10T10:00+09:00")
        res = self.client.get(reverse("planner:calendar_feed"), {"start": "2026-11-01T00:00:00+09:00",
                                                                  "end": "2026-12-01T00:00:00+09:00"})
        titles = [i["title"] for i in res.json()]
        self.assertEqual(len(titles), 2)
        self.assertTrue(any("資料を作る" in t for t in titles))
        self.assertIn("打ち合わせ", titles)

    @mock.patch("planner.views.ai.extract")
    def test_meeting_extract_and_confirm(self, extract):
        extract.return_value = ExtractResult("要約です", [
            Candidate("チラシを作成する", "佐藤", "来週金曜", date(2026, 11, 20)),
        ], "テスト AI")
        res = self.client.post(reverse("planner:meeting_create"), {
            "title": "定例", "held_on": "2026-11-10", "body": "・チラシは佐藤さんが来週金曜まで", "engine": "ollama",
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
        })
        self.assertRedirects(res, reverse("planner:meeting_detail", args=[meeting.pk]))
        self.assertEqual(sorted(meeting.todos.values_list("title", flat=True)), ["チラシを作成する", "会議室を予約する"])

    @mock.patch("planner.views.ai.extract", side_effect=AIError("接続できません"))
    def test_extract_failure_falls_back_to_manual(self, _):
        res = self.client.post(reverse("planner:meeting_create"), {
            "title": "定例", "held_on": "2026-11-10", "body": "本文", "engine": "ollama",
        }, follow=True)
        self.assertContains(res, "手入力で登録できます")

    def test_gemini_hidden_without_key(self):
        with override_settings(GEMINI_API_KEY=""):
            self.assertNotContains(self.client.get(reverse("planner:meeting_create")), "Gemini")
        with override_settings(GEMINI_API_KEY="dummy"):
            self.assertContains(self.client.get(reverse("planner:meeting_create")), "Gemini")

    def test_complete_not_ready(self):
        with override_settings(TINYGPT_WEIGHTS=self._missing_path()):
            data = self.client.get(reverse("planner:complete_api"), {"q": "資料"}).json()
        self.assertFalse(data["ready"])

    @staticmethod
    def _missing_path():
        from pathlib import Path
        return Path("does-not-exist") / "tinygpt.pt"
