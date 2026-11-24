import json
from dataclasses import dataclass, field

from .due_dates import parse_due, parse_when

SYSTEM_PROMPT = """あなたは会議の記録から ToDo と予定を抽出するアシスタントです。
入力は、箇条書きの議事録か、Google Meet などの文字起こし（「[時刻] 話者名: 発言」が並んだ会話）です。
次の JSON だけを返してください。
{"summary": "会議の要約（3行以内）",
 "tasks": [{"title": "タスク名", "assignee": "担当者", "due_text": "期限の原文"}],
 "events": [{"title": "予定名", "when_text": "日時の原文", "duration_text": "長さの原文"}]}
tasks のルール:
- 誰かがやると決まったことだけをタスクにする。決定事項、雑談、予定（会議・打ち合わせ）はタスクにしない。
- title は「〜する」の形の短い文にする。
- assignee は担当する人の名前。会話では「私がやります」「出します」と引き受けた話者の名前を入れる。
  頼まれて「了解です」「やります」と答えた人も担当者。「全員」「みんな」なら「全員」。決まっていなければ空文字。
- due_text は、そのタスクの期限として会話に出た表現をそのまま入れる（例「今週の金曜の18時までには」）。
  「いつまでに？」→「来週水曜までには」のように別の発言で答えていても、そのタスクの期限として入れる。
  日付を計算したり言い換えたりしない。期限が出ていなければ空文字。
events のルール:
- 日時が決まった会議・打ち合わせ・面談・顔合わせなどを入れる。「次回は〜から」も予定として入れる。
- 日にちが決まっていないもの、雑談で出ただけのもの（飲み会の話など）は入れない。
- title は「展示会主催者との最終確認」「次回定例」のように何の予定か分かる短い名前にする。
- when_text は日付と時刻の表現をそのまま入れる（例「今週金曜18時から」「12月3日の15時から」）。日付を計算しない。
- duration_text は「1時間くらい」「2時間」など長さの表現。出ていなければ空文字。"""

# Ollama の構造化出力に渡すスキーマ（Gemini では JSON 指定のみで使う）
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "assignee": {"type": "string"},
                    "due_text": {"type": "string"},
                },
                "required": ["title", "assignee", "due_text"],
            },
        },
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "when_text": {"type": "string"},
                    "duration_text": {"type": "string"},
                },
                "required": ["title", "when_text", "duration_text"],
            },
        },
    },
    "required": ["summary", "tasks", "events"],
}


class AIError(Exception):
    """AI に接続できない、または応答が読めないとき。画面ではメッセージとして表示する。"""


@dataclass
class Candidate:
    title: str
    assignee: str = ""
    due_text: str = ""
    due_date: object = None  # datetime.date | None


@dataclass
class EventCandidate:
    title: str
    when_text: str = ""
    start: object = None  # datetime.datetime（タイムゾーンなし）| None
    end: object = None
    all_day: bool = False


@dataclass
class ExtractResult:
    summary: str
    candidates: list = field(default_factory=list)
    engine_label: str = ""
    events: list = field(default_factory=list)


WEEKDAY_NAMES = "月火水木金土日"


def user_prompt(meeting_date, minutes):
    # 曜日も渡すと「今週金曜」などの表現を AI が取り違えにくい
    weekday = WEEKDAY_NAMES[meeting_date.weekday()]
    return f"会議日: {meeting_date.isoformat()}（{weekday}）\n\n会議の記録:\n{minutes}"


def parse_response(text, meeting_date, engine_label):
    """AI の応答 JSON を候補に変換する。期限の日付は AI に計算させず Python で求める。"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise AIError("AI の応答を JSON として読めませんでした。") from e
    if not isinstance(data, dict):
        raise AIError("AI の応答の形式が想定と違います。")

    candidates = []
    for item in data.get("tasks") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        due_text = str(item.get("due_text") or "").strip()
        candidates.append(Candidate(
            title=title,
            assignee=str(item.get("assignee") or "").strip(),
            due_text=due_text,
            due_date=parse_due(due_text, meeting_date),
        ))

    events = []
    for item in data.get("events") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        when_text = str(item.get("when_text") or "").strip()
        start, end, all_day = parse_when(when_text, str(item.get("duration_text") or ""), meeting_date)
        events.append(EventCandidate(title, when_text, start, end, all_day))
    return ExtractResult(str(data.get("summary") or "").strip(), candidates, engine_label, events)
