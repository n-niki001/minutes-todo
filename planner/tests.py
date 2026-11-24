from datetime import date, datetime
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .ai import AIError, Candidate, ExtractResult
from .ai.base import calendar_table, parse_response
from .ai.http import post_json
from .ai.openai_compat import OpenAICompatExtractor
from .models import Event, Meeting, Todo

TUESDAY = date(2026, 11, 10)


class PromptTests(TestCase):
    def test_calendar_table_marks_weeks_and_month_end(self):
        table = calendar_table(TUESDAY)
        self.assertIn("2026-11-10 | 火 | 今週・会議日", table)
        self.assertIn("2026-11-20 | 金 | 来週", table)
        self.assertIn("2026-11-23 | 月 | 再来週", table)
        self.assertIn("2026-11-30 | 月 | 3週間後・11月末", table)
        # 「来月末」も表から引けること
        self.assertIn("2026-12-31 | 木 |", table)


class ParseResponseTests(TestCase):
    def test_converts_tasks_and_dates(self):
        text = ('{"title": "展示会準備", "summary": "要約", "tasks": ['
                '{"title": "チラシを作成する", "assignee": "佐藤", "due_text": "来週金曜まで", "due_date": "2026-11-20"},'
                '{"title": "", "assignee": "", "due_text": "", "due_date": ""},'
                '{"title": "予算案を確認する", "assignee": "全員", "due_text": "", "due_date": ""}]}')
        result = parse_response(text, "test")
        self.assertEqual((result.title, result.summary), ("展示会準備", "要約"))
        self.assertEqual([c.title for c in result.candidates], ["チラシを作成する", "予算案を確認する"])
        self.assertEqual(result.candidates[0].due_date, date(2026, 11, 20))
        self.assertIsNone(result.candidates[1].due_date)

    def test_converts_events(self):
        text = ('{"summary": "", "tasks": [], "events": ['
                '{"title": "最終確認", "when_text": "今週金曜18時から", "start": "2026-11-13T18:00", "end": "2026-11-13T19:00", "all_day": false},'
                '{"title": "次回定例", "when_text": "12月1日", "start": "2026-12-01", "end": "", "all_day": true},'
                '{"title": "顔合わせ", "when_text": "そのうち", "start": "", "end": "", "all_day": false},'
                '{"title": "終了が前", "when_text": "", "start": "2026-11-13T18:00", "end": "2026-11-13T17:00", "all_day": false}]}')
        events = parse_response(text, "test").events
        self.assertEqual((events[0].start, events[0].end, events[0].all_day),
                         (datetime(2026, 11, 13, 18), datetime(2026, 11, 13, 19), False))
        self.assertEqual((events[1].start, events[1].all_day), (datetime(2026, 12, 1), True))
        self.assertIsNone(events[2].start)
        self.assertIsNone(events[3].end)

    def test_invalid_dates_become_none(self):
        # AI が形式の違う値を返しても落ちず、確認画面で人が直せるよう空にする
        text = ('{"summary": "", "tasks": [{"title": "a", "assignee": "", "due_text": "", "due_date": "来週"}],'
                ' "events": [{"title": "b", "when_text": "", "start": "2026-02-30T10:00", "end": "", "all_day": false}]}')
        result = parse_response(text, "test")
        self.assertIsNone(result.candidates[0].due_date)
        self.assertIsNone(result.events[0].start)

    def test_missing_keys_are_ok(self):
        result = parse_response('{"summary": "", "tasks": []}', "test")
        self.assertEqual((result.events, result.title), ([], ""))

    def test_broken_json_raises(self):
        with self.assertRaises(AIError):
            parse_response("JSON ではない", "test")


class OpenAICompatExtractorTests(TestCase):
    def setUp(self):
        self.ex = OpenAICompatExtractor("Groq", "https://example.test/v1/chat/completions", "secret-key",
                                        "some/model", 30)

    @mock.patch("planner.ai.openai_compat.post_json")
    def test_sends_schema_and_reads_content(self, post_json):
        post_json.return_value = {"choices": [{"message": {"content": (
            '{"title": "定例", "summary": "要約", "tasks": [{"title": "資料を作る", "assignee": "佐藤",'
            ' "due_text": "金曜まで", "due_date": "2026-11-13"}], "events": []}')}}]}
        result = self.ex.extract(TUESDAY, "本文")

        url, body, timeout = post_json.call_args.args
        self.assertEqual(url, "https://example.test/v1/chat/completions")
        self.assertEqual(body["model"], "some/model")
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertEqual(post_json.call_args.kwargs["headers"], {"Authorization": "Bearer secret-key"})
        self.assertEqual(result.engine_label, "Groq（some/model）")
        self.assertEqual(result.candidates[0].due_date, date(2026, 11, 13))

    @mock.patch("planner.ai.openai_compat.post_json", return_value={"choices": [{"message": {"content": None}}]})
    def test_empty_content_raises(self, _):
        with self.assertRaises(AIError):
            self.ex.extract(TUESDAY, "本文")

    @mock.patch("planner.ai.openai_compat.post_json", return_value={"error": "x"})
    def test_unexpected_shape_raises(self, _):
        with self.assertRaises(AIError):
            self.ex.extract(TUESDAY, "本文")


class PostJsonRetryTests(TestCase):
    @staticmethod
    def _http_error(code):
        import io
        import urllib.error
        return urllib.error.HTTPError("https://example.test", code, "err", {}, io.BytesIO(b'{"error": "busy"}'))

    @mock.patch("planner.ai.http.time.sleep")
    @mock.patch("planner.ai.http.urllib.request.urlopen")
    def test_retries_when_busy_then_succeeds(self, urlopen, sleep):
        import io
        ok = mock.MagicMock()
        ok.__enter__.return_value = io.BytesIO(b'{"ok": true}')
        urlopen.side_effect = [self._http_error(503), ok]
        self.assertEqual(post_json("https://example.test", {}, 5), {"ok": True})
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once()

    @mock.patch("planner.ai.http.time.sleep")
    @mock.patch("planner.ai.http.urllib.request.urlopen")
    def test_gives_up_after_retries(self, urlopen, _):
        urlopen.side_effect = lambda *a, **k: (_ for _ in ()).throw(self._http_error(503))
        with self.assertRaisesRegex(AIError, "混雑"):
            post_json("https://example.test", {}, 5)
        self.assertEqual(urlopen.call_count, 3)

    @mock.patch("planner.ai.http.urllib.request.urlopen")
    def test_other_errors_are_not_retried(self, urlopen):
        urlopen.side_effect = self._http_error(401)
        with self.assertRaisesRegex(AIError, "HTTP 401"):
            post_json("https://example.test", {}, 5)
        self.assertEqual(urlopen.call_count, 1)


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

    def test_confirm_requires_start_for_kept_event(self):
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="本文")
        res = self.client.post(reverse("planner:meeting_confirm", args=[meeting.pk]), {
            "form-TOTAL_FORMS": "0", "form-INITIAL_FORMS": "0",
            "event-TOTAL_FORMS": "1", "event-INITIAL_FORMS": "1",
            "event-0-keep": "on", "event-0-title": "顔合わせ", "event-0-start": "",
        })
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "開始日時を入れてください。")
        self.assertFalse(Event.objects.exists())

    @mock.patch("planner.views.ai.extract", side_effect=AIError("接続できません"))
    def test_extract_failure_falls_back_to_manual(self, _):
        res = self.client.post(reverse("planner:meeting_create"), {
            "title": "定例", "held_on": "2026-11-10", "body": "本文", "engine": "ollama",
        }, follow=True)
        self.assertContains(res, "手入力で登録できます")
        # タイトル空欄で AI も失敗したときは、仮のタイトルが残る
        self.client.post(reverse("planner:meeting_create"), {
            "title": "", "held_on": "2026-11-10", "body": "本文", "engine": "ollama",
        })
        self.assertTrue(Meeting.objects.filter(title="2026/11/10 の会議").exists())

    @mock.patch("planner.views.ai.extract")
    def test_blank_title_uses_ai_title(self, extract):
        extract.return_value = ExtractResult("要約", [], "テスト AI", [], "展示会準備の打ち合わせ")
        self.client.post(reverse("planner:meeting_create"), {
            "title": "", "held_on": "2026-11-10", "body": "本文", "engine": "ollama",
        })
        self.client.post(reverse("planner:meeting_create"), {
            "title": "自分で付けた名前", "held_on": "2026-11-10", "body": "本文", "engine": "ollama",
        })
        self.assertEqual(sorted(Meeting.objects.values_list("title", flat=True)),
                         ["展示会準備の打ち合わせ", "自分で付けた名前"])

    def test_engines_without_key_are_shown_disabled(self):
        no_keys = {"GEMINI_API_KEY": "", "GROQ_API_KEY": "", "OPENROUTER_API_KEY": ""}
        with override_settings(**no_keys):
            res = self.client.get(reverse("planner:meeting_create"))
            # 選択肢としては見せるが、選べないようにして設定名を案内する
            self.assertEqual([v for v, _ in res.context["form"].fields["engine"].choices], ["ollama"])
            for name in ["Gemini", "Groq", "OpenRouter"]:
                self.assertContains(res, f"{name}（")
            self.assertContains(res, "API キー未設定", count=3)
            self.assertContains(res, "GROQ_API_KEY")
            # キーのない AI を送っても受け付けない
            res = self.client.post(reverse("planner:meeting_create"), {
                "title": "定例", "held_on": "2026-11-10", "body": "本文", "engine": "groq"})
            self.assertEqual(res.status_code, 200)
            self.assertFalse(Meeting.objects.exists())

    def test_engines_with_key_are_selectable(self):
        with override_settings(GEMINI_API_KEY="dummy", GROQ_API_KEY="dummy", OPENROUTER_API_KEY="dummy"):
            res = self.client.get(reverse("planner:meeting_create"))
            self.assertEqual([v for v, _ in res.context["form"].fields["engine"].choices],
                             ["ollama", "gemini", "groq", "openrouter"])
            self.assertNotContains(res, "API キー未設定")

    def test_set_status_returns_json_for_fetch(self):
        t = Todo.objects.create(title="資料を作る")
        res = self.client.post(reverse("planner:todo_set_status", args=[t.pk]), {"status": "done"},
                               HTTP_ACCEPT="application/json")
        self.assertEqual(res.json(), {"status": "done", "label": "完了"})
        t.refresh_from_db()
        self.assertEqual(t.status, Todo.Status.DONE)

        res = self.client.post(reverse("planner:todo_set_status", args=[t.pk]), {"status": "bogus"},
                               HTTP_ACCEPT="application/json")
        self.assertEqual(res.status_code, 400)

    def test_todo_list_counts_by_status(self):
        Todo.objects.create(title="a")
        Todo.objects.create(title="b", status=Todo.Status.DONE)
        res = self.client.get(reverse("planner:todo_list"))
        self.assertEqual(res.context["counts"], {"open": 1, "all": 2})
        self.assertIn(("done", "完了", 1), res.context["status_tabs"])

    def test_complete_not_ready(self):
        with override_settings(TINYGPT_WEIGHTS=self._missing_path()):
            data = self.client.get(reverse("planner:complete_api"), {"q": "資料"}).json()
        self.assertFalse(data["ready"])

    @staticmethod
    def _missing_path():
        from pathlib import Path
        return Path("does-not-exist") / "tinygpt.pt"
