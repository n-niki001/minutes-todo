import json
from dataclasses import dataclass, field

from .due_dates import parse_due

SYSTEM_PROMPT = """あなたは議事録から ToDo を抽出するアシスタントです。
次の JSON だけを返してください。
{"summary": "議事録の要約（3行以内）", "tasks": [{"title": "タスク名", "assignee": "担当者", "due_text": "期限の原文"}]}
ルール:
- 誰かがやると決まったことだけをタスクにする。決定事項や次回開催日はタスクにしない。
- title は「〜する」の形の短い文にする。
- assignee は議事録に書かれた名前だけを入れる。「全員」と書かれていれば「全員」。書かれていなければ空文字。
- due_text は、そのタスクの行に書かれた期限の表現をそのまま入れる。書かれていなければ空文字。別の行の期限を使わない。"""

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
    },
    "required": ["summary", "tasks"],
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
class ExtractResult:
    summary: str
    candidates: list = field(default_factory=list)
    engine_label: str = ""


def user_prompt(meeting_date, minutes):
    return f"会議日: {meeting_date.isoformat()}\n\n議事録:\n{minutes}"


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
    return ExtractResult(str(data.get("summary") or "").strip(), candidates, engine_label)
