"""テンプレート以外の学習データ（Gemini に作らせた会話、確認画面で人が直した結果）を読み込む。

どちらも「行のリスト」と「各行の正解（なし / T|… / E|…）」の組にそろえて返す。
"""
import json

from django.conf import settings

NONE_ANSWER = "なし"
# 「資料を作成する」の「を作成する」のように、どのタスクにも出てくる部分は行探しの手がかりにしない
COMMON_CHARS = set("をにがはのでとするしますてたです、。")
# タスク名・予定名の文字が、これより少ししか入っていない行は手がかりにしない
MIN_OVERLAP = 2


def distilled_dialogues():
    """data/distill/gemini.jsonl に貯めた会話を読む。無ければ空。"""
    path = settings.DISTILL_DATA
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [(r["lines"], r["answers"]) for r in rows]


def _find_line(lines, phrase, title):
    """その項目が決まった行を推定する。期限・日時の言い方が出てくる最後の行、無ければ名前の文字がいちばん多く入った行。"""
    if phrase:
        hits = [i for i, line in enumerate(lines) if phrase in line]
        if hits:
            return hits[-1]
    core = set(title.split("：")[-1]) - COMMON_CHARS
    best, best_overlap = None, MIN_OVERLAP - 1
    for i, line in enumerate(lines):
        overlap = len(core & set(line))
        if overlap > best_overlap:
            best, best_overlap = i, overlap
    return best


def feedback_dialogues():
    """確認画面で人が登録した結果を、会話の行に割り当てて正解にする。チェックを外した項目は「なし」として学ぶ。"""
    from planner.models import ExtractionFeedback

    dialogues = []
    for fb in ExtractionFeedback.objects.all():
        lines = [line.strip() for line in fb.transcript.splitlines() if line.strip()]
        answers = [NONE_ANSWER] * len(lines)
        for t in fb.final_tasks:
            i = _find_line(lines, t.get("due_text", ""), t["title"])
            if i is not None and answers[i] == NONE_ANSWER:
                answers[i] = f"T|{t.get('assignee', '')}|{t['title']}|{t.get('due_text', '')}"
        for e in fb.final_events:
            i = _find_line(lines, e.get("when_text", ""), e["title"])
            if i is not None and answers[i] == NONE_ANSWER:
                answers[i] = f"E|{e['title']}|{e.get('when_text', '')}|"
        if lines:
            dialogues.append((lines, answers))
    return dialogues
