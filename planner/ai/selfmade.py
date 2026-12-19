"""自作 LLM（minutesgpt）で抽出する。

自作モデルは「明日まで」「今週の金曜の18時から」などの言い方を抜き出すところまでで、
日付の計算・要約・タイトル付けはできない。日付・日時は空欄にして確認画面で人に入れてもらい、
タイトルは抜き出した話題名か、会話の最初の発言から作る。
"""
import re

from .base import Candidate, EventCandidate, ExtractResult

TOPIC_SEP = "："
MAX_TITLE_TOPICS = 3
MAX_TITLE_CHARS = 30
# 「[00:01:23] 佐藤 健太: 」のような、文字起こしの時刻と話者名
SPEAKER_PREFIX = re.compile(r"^\[[\d:]+\]\s*[^:：]{1,20}[:：]\s*")


def guess_title(items, minutes):
    """「会議A：資料を作る」の「会議A」のような話題名を並べる。無ければ最初の発言を短くして使う。"""
    topics = []
    for item in items:
        if TOPIC_SEP in item["title"]:
            topic = item["title"].split(TOPIC_SEP)[0]
            if topic not in topics:
                topics.append(topic)
    if topics:
        return "・".join(topics[:MAX_TITLE_TOPICS]) + " の打ち合わせ"
    first = next((line.strip() for line in minutes.splitlines() if line.strip()), "")
    first = SPEAKER_PREFIX.sub("", first)
    return first[:MAX_TITLE_CHARS] + ("…" if len(first) > MAX_TITLE_CHARS else "")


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
        # 要約は作れないので空にし、議事録の一覧に案内文が要約として残らないようにする
        notice = "自作 LLM は日付を計算できないため、期限・日時は確認画面で入力してください。"
        return ExtractResult("", candidates, self.label, events, guess_title(items, minutes), notice)
