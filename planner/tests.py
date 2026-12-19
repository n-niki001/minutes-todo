import json
import random
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .ai import AIError, Candidate, ExtractResult
from .ai.base import calendar_table, parse_response
from .ai.http import post_json
from .ai.selfmade import SelfMadeExtractor, guess_title
from .minutesgpt.data import examples_from_labeled, format_answer, make_examples, window
from .minutesgpt.distill import parse_dialogue
from .minutesgpt.extract import parse_answer
from .minutesgpt.sources import feedback_dialogues
from .models import Event, ExtractionFeedback, Meeting, Team, Todo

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


class MinutesGptDataTests(TestCase):
    def test_answer_format_and_topic_prefix(self):
        self.assertEqual(format_answer(None, "雑談"), "なし")
        self.assertEqual(format_answer(("T", "佐藤", "コピー案を出す", "明日まで"), "次、会議Aの件。\n佐藤さん…"),
                         "T|佐藤|会議A：コピー案を出す|明日まで")
        self.assertEqual(format_answer(("E", "定例", "今週の金曜の15時", ""), "定例、…"), "E|定例|今週の金曜の15時|")

    def test_examples_have_answers_for_every_kind(self):
        random.seed(0)
        answers = [a for _, a in make_examples(200)]
        self.assertTrue(any(a.startswith("T|") for a in answers))
        self.assertTrue(any(a.startswith("E|") for a in answers))
        self.assertIn("なし", answers)

    def test_window_keeps_last_lines(self):
        self.assertEqual(window(["1", "2", "3", "4", "5"], 4), ["2", "3", "4", "5"])
        self.assertEqual(window(["1", "2"], 0), ["1"])

    def test_parse_answer(self):
        self.assertEqual(parse_answer("T|佐藤|資料を作る|明日まで"),
                         {"kind": "T", "assignee": "佐藤", "title": "資料を作る", "due_text": "明日まで"})
        self.assertEqual(parse_answer("E|定例|金曜の15時|1時間")["when_text"], "金曜の15時")
        for broken in ["なし", "T|佐藤|", "E||金曜|", "X|a|b|c"]:
            with self.subTest(broken=broken):
                self.assertIsNone(parse_answer(broken))

    @mock.patch("planner.minutesgpt.extract.extract_items", return_value=[
        {"kind": "T", "assignee": "佐藤", "title": "資料を作る", "due_text": "明日まで"},
        {"kind": "E", "title": "定例", "when_text": "金曜の15時", "duration_text": "1時間"},
    ])
    def test_selfmade_extractor_leaves_dates_blank(self, _):
        result = SelfMadeExtractor().extract(TUESDAY, "本文")
        self.assertEqual([(c.title, c.assignee, c.due_text, c.due_date) for c in result.candidates],
                         [("資料を作る", "佐藤", "明日まで", None)])
        self.assertEqual([(e.title, e.when_text, e.start) for e in result.events], [("定例", "金曜の15時 1時間", None)])

    def test_not_ready_without_weights(self):
        with override_settings(MINUTESGPT_WEIGHTS=Path("does-not-exist") / "minutesgpt.pt"):
            self.assertFalse(SelfMadeExtractor().available())


class MinutesGptSourcesTests(TestCase):
    def test_parse_distilled_dialogue(self):
        lines = [{"text": f"雑談{i}", "answer": "なし"} for i in range(10)]
        lines += [{"text": "佐藤さん明日までにお願い", "answer": "T|佐藤|採用の件：資料を作る|明日まで"},
                  {"text": "壊れた答え", "answer": "T|佐藤"}]
        parsed = parse_dialogue(json.dumps({"lines": lines}, ensure_ascii=False))
        self.assertEqual(parsed[1][-2:], ["T|佐藤|採用：資料を作る|明日まで", "なし"])
        self.assertIsNone(parse_dialogue('{"lines": [{"text": "短すぎる", "answer": "なし"}]}'))
        self.assertIsNone(parse_dialogue("JSON ではない"))

    def setUp(self):
        self.user = User.objects.create_user("me", password="pass-for-test")

    def test_feedback_items_are_placed_on_lines(self):
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="x", owner=self.user)
        ExtractionFeedback.objects.create(
            meeting=meeting, engine="selfmade",
            transcript="寒いですね。\n佐藤さん、チラシお願いできます？\n明日までに出します。\n打ち合わせは金曜の15時からで。",
            final_tasks=[{"title": "チラシを出す", "assignee": "佐藤", "due_text": "明日までに"}],
            final_events=[{"title": "打ち合わせ", "when_text": "金曜の15時から"}],
        )
        [(lines, answers)] = feedback_dialogues()
        self.assertEqual(answers, ["なし", "なし", "T|佐藤|チラシを出す|明日までに", "E|打ち合わせ|金曜の15時から|"])

    def test_feedback_without_phrase_uses_title_overlap(self):
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="x", owner=self.user)
        ExtractionFeedback.objects.create(
            meeting=meeting, engine="gemini", transcript="寒いですね。\nアンケートの集計、全員でやりましょう。",
            final_tasks=[{"title": "アンケートを集計する", "assignee": "全員", "due_text": ""}],
        )
        [(_, answers)] = feedback_dialogues()
        self.assertEqual(answers, ["なし", "T|全員|アンケートを集計する|"])

    def test_examples_from_labeled_keep_all_items(self):
        random.seed(0)
        examples = examples_from_labeled(["a", "b", "c"], ["なし", "T|佐藤|x|", "なし"], none_keep_rate=0)
        self.assertEqual(examples, [("a\nb", "T|佐藤|x|")])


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

    @mock.patch("planner.views.ai.extract")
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

    @mock.patch("planner.views.ai.extract", side_effect=AIError("接続できません"))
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

    @mock.patch("planner.views.ai.extract")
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
        with override_settings(TINYGPT_WEIGHTS=self._missing_path()):
            data = self.client.get(reverse("planner:complete_api"), {"q": "資料"}).json()
        self.assertFalse(data["ready"])

    @staticmethod
    def _missing_path():
        from pathlib import Path
        return Path("does-not-exist") / "tinygpt.pt"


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


class SignupTests(TestCase):
    def test_signup_logs_in_and_links_to_login(self):
        res = self.client.get(reverse("planner:signup"))
        self.assertContains(res, reverse("login"))
        res = self.client.post(reverse("planner:signup"), {
            "username": "newcomer", "password1": "a-long-pass-1234", "password2": "a-long-pass-1234",
        })
        self.assertRedirects(res, reverse("planner:calendar"))
        self.assertEqual(self.client.get(reverse("planner:calendar")).status_code, 200)

    def test_login_page_links_to_signup(self):
        self.assertContains(self.client.get(reverse("login")), reverse("planner:signup"))


@override_settings(MINUTESGPT_WEIGHTS=Path("does-not-exist") / "minutesgpt.pt")
class SharingTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("me", password="pass-for-test")
        self.other = User.objects.create_user("other", password="pass-for-test")
        self.client.force_login(self.me)

    def test_others_private_items_are_hidden(self):
        mine = Todo.objects.create(title="自分の", owner=self.me)
        theirs = Todo.objects.create(title="他人の", owner=self.other)
        meeting = Meeting.objects.create(title="他人の議事録", held_on=TUESDAY, body="x", owner=self.other)
        res = self.client.get(reverse("planner:todo_list"))
        self.assertContains(res, mine.title)
        self.assertNotContains(res, theirs.title)
        self.assertEqual(self.client.get(reverse("planner:todo_update", args=[theirs.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("planner:meeting_detail", args=[meeting.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("planner:todo_set_status", args=[theirs.pk]),
                                          {"status": "done"}).status_code, 404)

    def test_team_items_are_shared_but_only_owner_deletes(self):
        team = Team.objects.create(name="営業部")
        team.members.add(self.me, self.other)
        shared = Todo.objects.create(title="共有の", owner=self.other, team=team, due_date=TUESDAY)
        self.assertContains(self.client.get(reverse("planner:todo_list")), "共有の")
        feed = self.client.get(reverse("planner:calendar_feed")).json()
        self.assertEqual([i["extendedProps"]["team"] for i in feed], ["営業部"])
        res = self.client.get(reverse("planner:todo_update", args=[shared.pk]))
        self.assertEqual(res.status_code, 200)
        # 持ち主でなければ、削除と共有先の変更はできない
        self.assertNotContains(res, reverse("planner:todo_delete", args=[shared.pk]))
        self.assertNotIn("team", res.context["form"].fields)
        self.assertEqual(self.client.post(reverse("planner:todo_delete", args=[shared.pk])).status_code, 404)

    def test_meeting_list_counts_are_not_multiplied_by_members(self):
        team = Team.objects.create(name="営業部")
        team.members.add(self.me, self.other)
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="x", owner=self.me, team=team)
        Todo.objects.create(title="a", owner=self.me, team=team, meeting=meeting)
        res = self.client.get(reverse("planner:meeting_list"))
        self.assertEqual([m.todo_count for m in res.context["object_list"]], [1])

    def test_create_join_and_leave_team(self):
        self.client.post(reverse("planner:team_create"), {"name": "企画"})
        team = Team.objects.get()
        self.assertEqual(list(team.members.all()), [self.me])

        self.client.force_login(self.other)
        res = self.client.post(reverse("planner:team_join"), {"invite_code": f" {team.invite_code.lower()} "})
        self.assertRedirects(res, reverse("planner:team_list"))
        self.assertEqual(team.members.count(), 2)
        res = self.client.post(reverse("planner:team_join"), {"invite_code": "NOSUCH00"})
        self.assertContains(res, "見つかりません")

        # 最後の1人が抜けたらチームは消え、共有していたものは持ち主だけのものに戻る
        todo = Todo.objects.create(title="共有の", owner=self.other, team=team)
        self.client.post(reverse("planner:team_leave", args=[team.pk]))
        self.client.force_login(self.me)
        self.client.post(reverse("planner:team_leave", args=[team.pk]))
        self.assertFalse(Team.objects.exists())
        todo.refresh_from_db()
        self.assertIsNone(todo.team)

    def test_new_items_get_owner_and_team(self):
        team = Team.objects.create(name="営業部")
        team.members.add(self.me)
        self.client.post(reverse("planner:todo_create"), {"title": "資料", "status": "todo", "team": team.pk})
        todo = Todo.objects.get()
        self.assertEqual((todo.owner, todo.team), (self.me, team))
        # 入っていないチームには共有できない
        other_team = Team.objects.create(name="よそ")
        res = self.client.post(reverse("planner:todo_create"), {"title": "x", "status": "todo", "team": other_team.pk})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Todo.objects.count(), 1)
