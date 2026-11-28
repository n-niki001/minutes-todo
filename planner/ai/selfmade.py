"""自作 LLM（minutesgpt）で抽出する。

自作モデルは「明日まで」「今週の金曜の18時から」などの言い方を抜き出すところまでで、
日付の計算はできないため、日付・日時は空欄にして確認画面で人に入れてもらう。
"""
from .base import Candidate, EventCandidate, ExtractResult


class SelfMadeExtractor:
    label = "自作 LLM（minutesgpt）"

    def available(self):
        from planner.minutesgpt.extract import is_ready

        return is_ready()

    def extract(self, meeting_date, minutes):
        from planner.minutesgpt.extract import extract_items

        items = extract_items(minutes)
        candidates = [Candidate(i["title"], i["assignee"], i["due_text"]) for i in items if i["kind"] == "T"]
        events = [EventCandidate(i["title"], " ".join(filter(None, [i["when_text"], i["duration_text"]])))
                  for i in items if i["kind"] == "E"]
        summary = (f"自作 LLM が ToDo {len(candidates)} 件・予定 {len(events)} 件を見つけました。"
                   "日付は計算できないため、確認画面で入力してください。")
        return ExtractResult(summary, candidates, self.label, events)
