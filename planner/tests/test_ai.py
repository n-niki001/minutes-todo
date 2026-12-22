"""AI（Gemini への指示・応答の読み取り・通信の再試行・自作 LLM のタイトル付け）のテスト。"""
from datetime import date, datetime
from unittest import mock

from django.test import TestCase

from ..ai import AIError
from ..ai.base import calendar_table, parse_response
from ..ai.http import post_json
from ..ai.selfmade import SelfMadeExtractor, guess_title
from .common import TUESDAY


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
    def test_invalid_api_key_is_explained(self, urlopen):
        import io
        import urllib.error
        body = (b'{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", '
                b'"status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}')
        urlopen.side_effect = urllib.error.HTTPError("https://example.test", 400, "err", {}, io.BytesIO(body))
        with self.assertRaisesRegex(AIError, "GEMINI_API_KEY"):
            post_json("https://example.test", {}, 5)

    @mock.patch("planner.ai.http.urllib.request.urlopen")
    def test_other_errors_are_not_retried(self, urlopen):
        urlopen.side_effect = self._http_error(401)
        with self.assertRaisesRegex(AIError, "HTTP 401"):
            post_json("https://example.test", {}, 5)
        self.assertEqual(urlopen.call_count, 1)


class SelfMadeTitleTests(TestCase):
    def test_title_from_topics(self):
        items = [{"title": "会議A：資料を作る"}, {"title": "会議B：会場を予約する"}, {"title": "会議A：定例"}]
        self.assertEqual(guess_title(items, "本文"), "会議A・会議B の打ち合わせ")

    def test_title_from_first_line_without_speaker(self):
        minutes = "\n[00:00:05] 佐藤 健太: 展示会の準備について話しましょう\n次の行"
        self.assertEqual(guess_title([], minutes), "展示会の準備について話しましょう")

    @mock.patch("planner.minutesgpt.extract.extract_items", return_value=[])
    def test_selfmade_keeps_notice_out_of_summary(self, _):
        result = SelfMadeExtractor().extract(TUESDAY, "今日は寒いですね")
        self.assertEqual(result.summary, "")
        self.assertIn("日付", result.notice)
