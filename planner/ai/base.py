import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

SYSTEM_PROMPT = """あなたは会議の記録から ToDo と予定を抽出するアシスタントです。
入力は会議の文字起こしです。話者名がなく発言だけが並んでいることも、見出しや前置きがないこともあります。
一つの会話の中で「会議A」「Bの件」のように複数の話題や予定が混ざって出てくることがあります。
次の JSON だけを返してください。
{"title": "会議のタイトル",
 "summary": "会議の要約（3行以内）",
 "tasks": [{"title": "タスク名", "assignee": "担当者", "due_text": "期限の原文", "due_date": "YYYY-MM-DD"}],
 "events": [{"title": "予定名", "when_text": "日時の原文", "start": "YYYY-MM-DDTHH:MM", "end": "YYYY-MM-DDTHH:MM", "all_day": false}]}

全体のルール:
- title は会話の内容が分かる短い名前にする（例「展示会準備と新商品企画の打ち合わせ」）。
- 会話の中で「会議A」「経費精算の件」のように話題の名前が出てきたときだけ、tasks と events の title の先頭に付ける。
  例「会議A：チラシのコピー案を出す」「会議A：主催者との最終確認」。人の名前は話題名にしない。
- 同じことを tasks と events の両方に入れない。日時の決まった集まりは events だけに入れる。
- 雑談（天気、食事、趣味、引っ越しなど）は tasks にも events にも入れない。

日付のルール:
- 入力の「日付表」を見て、会話の表現に当たる日付を表から選ぶ。自分で日数を数えて計算しない。
- 「今週」「来週」「再来週」は日付表の「週」の列で判断する。「金曜まで」のように週が付かないときは、会議日より後で最初のその曜日。
- 年の書かれていない「12月3日」などは、会議日以降で最初に来るその日付。
- 日付が決められないときは空文字にする。

tasks のルール:
- 誰かがやると決まったことだけをタスクにする。決定事項や予定（会議・打ち合わせ）はタスクにしない。
- title は「〜する」の形の短い文にする。
- assignee は会話に出てきた名前から判断する。「佐藤さんお願いできますか」「はい」なら「佐藤」。
  「全員」「みんな」なら「全員」。「私」「僕」は名前ではないので入れない。誰か分からないときや、決まっていないときは空文字。
- due_text はそのタスクの期限として会話に出た表現をそのまま入れる。別の発言で答えていてもよい。出ていなければ空文字。
- due_date は due_text に当たる日付。

events のルール:
- 日時が決まった会議・打ち合わせ・面談・顔合わせなどを入れる。「次回は〜から」も入れる。
- 日にちが決まっていないものは入れない。
- when_text は会話に出た日時の表現をそのまま入れる。
- start は開始日時。時刻が出ていなければ日付だけ（YYYY-MM-DD）にして all_day を true にする。
- end は「15時〜16時」の終わりの時刻や、「1時間くらい」から求めた終了日時。分からなければ空文字。"""

# Ollama の構造化出力に渡すスキーマ（Gemini では JSON 指定のみで使う）
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "assignee": {"type": "string"},
                    "due_text": {"type": "string"},
                    "due_date": {"type": "string"},
                },
                "required": ["title", "assignee", "due_text", "due_date"],
            },
        },
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "when_text": {"type": "string"},
                    "start": {"type": "string"},
                    "end": {"type": "string"},
                    "all_day": {"type": "boolean"},
                },
                "required": ["title", "when_text", "start", "end", "all_day"],
            },
        },
    },
    "required": ["title", "summary", "tasks", "events"],
}

WEEKDAY_NAMES = "月火水木金土日"
DAYS_IN_WEEK = 7
# 日付表に載せる週の数。「来月末」まで引けるよう2か月ほど先まで出す
CALENDAR_WEEKS = 9
WEEK_LABELS = {0: "今週", 1: "来週", 2: "再来週"}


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
    title: str = ""


def calendar_table(meeting_date):
    """AI に渡す日付表。小さなモデルは日数の計算を間違えやすいので、計算せず表から引けるようにする。"""
    monday = meeting_date - timedelta(days=meeting_date.weekday())
    lines = ["日付表（週は月曜始まり）:", "日付 | 曜日 | 週"]
    for i in range(CALENDAR_WEEKS * DAYS_IN_WEEK):
        d = monday + timedelta(days=i)
        week = i // DAYS_IN_WEEK
        notes = [WEEK_LABELS.get(week, f"{week}週間後")]
        if d == meeting_date:
            notes.append("会議日")
        if (d + timedelta(days=1)).month != d.month:
            notes.append(f"{d.month}月末")
        lines.append(f"{d.isoformat()} | {WEEKDAY_NAMES[d.weekday()]} | {'・'.join(notes)}")
    return "\n".join(lines)


def user_prompt(meeting_date, minutes):
    weekday = WEEKDAY_NAMES[meeting_date.weekday()]
    return (f"会議日: {meeting_date.isoformat()}（{weekday}）\n\n{calendar_table(meeting_date)}\n\n"
            f"会議の文字起こし:\n{minutes}")


def _text(item, key):
    return str(item.get(key) or "").strip()


def _to_date(value):
    """AI が返した日付を読む。形式が違えば None にして、確認画面で人が直す。"""
    try:
        return date.fromisoformat(value[:10])
    except (TypeError, ValueError):
        return None


def _to_datetime(value):
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def parse_response(text, engine_label):
    """AI の応答 JSON を候補に変換する。日付・時刻は AI が出した値をそのまま使う。"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise AIError("AI の応答を JSON として読めませんでした。") from e
    if not isinstance(data, dict):
        raise AIError("AI の応答の形式が想定と違います。")

    candidates = [
        Candidate(_text(item, "title"), _text(item, "assignee"), _text(item, "due_text"),
                  _to_date(_text(item, "due_date")))
        for item in data.get("tasks") or []
        if isinstance(item, dict) and _text(item, "title")
    ]

    events = []
    for item in data.get("events") or []:
        if not isinstance(item, dict) or not _text(item, "title"):
            continue
        start = _to_datetime(_text(item, "start"))
        end = _to_datetime(_text(item, "end"))
        if start and end and end < start:
            end = None
        events.append(EventCandidate(_text(item, "title"), _text(item, "when_text"), start, end,
                                     bool(item.get("all_day"))))
    return ExtractResult(_text(data, "summary"), candidates, engine_label, events, _text(data, "title"))
