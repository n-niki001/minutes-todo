"""Gemini を「先生」にして、自作 LLM の学習データ（会話と各行の正解）を作らせる。

テンプレートでは作れない自然な言い回しを覚えさせるのが目的（蒸留）。
正解の形はテンプレートのデータ（data.py）とそろえ、同じ学習の仕組みで使えるようにする。
"""
import json
import random

from .data import NAMES, TOPICS
from .extract import NONE_ANSWER, parse_answer

THEMES = ["展示会の準備", "経費精算システムの切り替え", "新商品の企画", "採用活動", "社内研修", "顧客向けセミナー",
          "オフィス移転", "Webサイトのリニューアル", "年末の大掃除と忘年会", "予算の見直し", "新人の受け入れ",
          "アプリの不具合対応", "営業キャンペーン", "取引先との契約更新", "社内イベント", "品質トラブルの再発防止"]
STYLES = ["話者名なしで、発言だけが1行ずつ並ぶ（Google Meet の文字起こし風）",
          "「[00:01:23] 名前: 発言」の形で、時刻と話者名が付く",
          "話者名なしで、言い直しや「えーと」「あ、すみません」が多い話し言葉"]
MIN_LINES = 10

SYSTEM_PROMPT = """あなたは、会議の文字起こしと、その正解データを作る係です。
次の JSON だけを返してください。
{"lines": [{"text": "1行分の発言", "answer": "正解"}, ...]}

会話のルール:
- 日本の会社の、実際にありそうな会議の会話を 25〜40 行で書く。1要素が1発言（1行）。
- 雑談（天気、食事、家族、趣味など）を全体の2〜3割入れる。
- 複数の話題（「会議A」「◯◯の件」など）を行き来させる。話題名を言わずに続けることもある。
- 誰かが作業を引き受ける場面（ToDo）を 4〜8 個、日時の決まった集まり（予定）を 2〜4 個入れる。
- 期限や日時は「明日まで」「来週の水曜までに」「今週中」「12月10日の17時まで」「再来週の月曜の10時から」など、いろいろな言い方にする。
- 担当と期限が別の発言で出る、「私がやります」と名乗らずに引き受ける、全員へのお願い、
  予定の日時の変更、過去の会議の話、日程が未定の話、なども混ぜる。

answer のルール（各行に必ず1つ）:
- その行で ToDo の内容（担当・作業・期限）が出そろったら、その行に「T|担当者|タスク名|期限の言い方」。
  - 担当者は名字だけ（例「佐藤」）。全員なら「全員」。名乗らずに引き受けた・決まっていないなら空。
  - タスク名は「◯◯を△△する」の短い形。期限の言い方は会話に出た表現をそのまま（無ければ空）。
- その行で予定の日時が決まったら、その行に「E|予定名|日時の言い方|長さの言い方」（長さが無ければ空）。
  - 日時が変更されたときは、変更後の日時を言った行にだけ付ける。
- 直前の4行の中で「会議A」「◯◯の件」などの話題名が出ているときだけ、タスク名・予定名の先頭に「会議A：」のように付ける。
- それ以外の行（雑談、相づち、過去の話、未定の話など）は「なし」。
- 区切りの「|」はちょうど3つ。担当者や期限が空でも「T||資料を作る|」のように数を守る。"""


def user_prompt():
    """毎回ちがう会話になるよう、テーマ・形式・登場人物・話題名をくじで決めて渡す。"""
    return (f"テーマ: {'、'.join(random.sample(THEMES, 2))}\n"
            f"形式: {random.choice(STYLES)}\n"
            f"登場人物の名字の例: {'、'.join(random.sample(NAMES, 5))}\n"
            f"話題名の例: {'、'.join(random.sample(TOPICS, 3))}")


def parse_dialogue(text):
    """Gemini の答えを (行のリスト, 正解のリスト) にする。形の崩れた正解は「なし」に直す。"""
    try:
        data = json.loads(text)
        items = data["lines"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    lines, answers = [], []
    for item in items:
        if not isinstance(item, dict) or not str(item.get("text", "")).strip():
            continue
        # 話題名の付け方をテンプレートのデータ（「経費精算：」）とそろえる
        answer = str(item.get("answer") or NONE_ANSWER).strip().replace("の件：", "：")
        lines.append(str(item["text"]).strip())
        answers.append(answer if answer == NONE_ANSWER or parse_answer(answer) else NONE_ANSWER)
    if len(lines) < MIN_LINES:
        return None
    return lines, answers
