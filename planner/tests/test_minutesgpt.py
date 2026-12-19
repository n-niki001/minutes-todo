"""自作 LLM（minutesgpt）の学習データ作りと答えの読み取りのテスト。"""
import json
import random
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from ..ai.selfmade import SelfMadeExtractor
from ..minutesgpt.data import examples_from_labeled, format_answer, make_examples, window
from ..minutesgpt.distill import parse_dialogue
from ..minutesgpt.extract import parse_answer
from ..minutesgpt.sources import feedback_dialogues
from ..models import ExtractionFeedback, Meeting
from .common import TUESDAY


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
