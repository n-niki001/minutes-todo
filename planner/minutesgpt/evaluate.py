"""採点用の会話（eval/*.json）で、AI の抽出結果がどれだけ正解と合うかを数える。

一致の判定はゆるめにしている：
- ToDo：担当者が同じで、タスク名に正解のキーワードのどれかが入っていれば「見つけた」
- 予定：予定名に正解のキーワードのどれかが入っていれば「見つけた」
- 期限・日時：日付があれば正解の日付と比べ、無ければ（自作 LLM）言い方に正解の言葉が入っているかで見る
正解と結び付かなかった出力は「余計な出力」として数える。
"""
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

EVAL_DIR = Path(__file__).parent / "eval"


def load_sets():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(EVAL_DIR.glob("*.json"))]


@dataclass
class Score:
    name: str
    tasks_total: int = 0
    tasks_found: int = 0
    tasks_due_ok: int = 0
    events_total: int = 0
    events_found: int = 0
    events_time_ok: int = 0
    extra: int = 0
    misses: list = field(default_factory=list)

    def add(self, other):
        for key in ("tasks_total", "tasks_found", "tasks_due_ok", "events_total", "events_found",
                    "events_time_ok", "extra"):
            setattr(self, key, getattr(self, key) + getattr(other, key))
        self.misses += other.misses


def _has_keyword(title, keywords):
    return any(k in title for k in keywords)


def _due_ok(candidate, expected):
    if candidate.due_date:
        return candidate.due_date.isoformat() in expected["dates"]
    if not expected["dates"]:
        # 期限なしが正解のもの（「なるべく早めに」など）は、言い方が拾えていれば正解
        return expected["due"] in candidate.due_text or not candidate.due_text
    return bool(candidate.due_text) and expected["due"] in candidate.due_text


def _time_ok(event, expected):
    if event.start:
        return event.start.isoformat(timespec="minutes") == expected["start"]
    return bool(event.when_text) and expected["when"] in event.when_text


def score(eval_set, result):
    s = Score(eval_set["name"])
    tasks = list(result.candidates)
    for exp in eval_set["tasks"]:
        s.tasks_total += 1
        hit = next((c for c in tasks if c.assignee == exp["assignee"] and _has_keyword(c.title, exp["keywords"])), None)
        if hit is None:
            s.misses.append(f"ToDo なし: {exp['assignee'] or '（担当なし）'} {exp['keywords'][0]}")
            continue
        tasks.remove(hit)
        s.tasks_found += 1
        if _due_ok(hit, exp):
            s.tasks_due_ok += 1
        else:
            s.misses.append(f"期限ずれ: {hit.title}（{hit.due_text or '-'} / {hit.due_date or '-'}）")

    events = list(result.events)
    for exp in eval_set["events"]:
        s.events_total += 1
        hit = next((e for e in events if _has_keyword(e.title, exp["keywords"])), None)
        if hit is None:
            s.misses.append(f"予定なし: {exp['keywords'][0]}")
            continue
        events.remove(hit)
        s.events_found += 1
        if _time_ok(hit, exp):
            s.events_time_ok += 1
        else:
            s.misses.append(f"日時ずれ: {hit.title}（{hit.when_text or '-'} / {hit.start or '-'}）")

    s.extra = len(tasks) + len(events)
    s.misses += [f"余計な ToDo: {c.title}" for c in tasks] + [f"余計な予定: {e.title}" for e in events]
    return s


def held_on(eval_set):
    return date.fromisoformat(eval_set["held_on"])


