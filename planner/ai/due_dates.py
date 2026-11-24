"""「来週金曜」「11月末」などの期限の表現を、会議日を基準に日付へ変換する。

LLM は日付の計算を間違えやすいため、表現の抜き出しだけを LLM に任せ、計算はここで行う。
読めない表現は None を返し、確認画面で人が入力する。
"""
import calendar
import re
from datetime import date, timedelta

WEEKDAYS = "月火水木金土日"
DAYS_IN_WEEK = 7


def _to_int(s):
    # 全角数字も int() で読める
    return int(s)


def _month_end(year, month):
    return date(year, month, calendar.monthrange(year, month)[1])


def _add_months(year, month, n):
    month += n
    year += (month - 1) // 12
    month = (month - 1) % 12 + 1
    return year, month


def _safe_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _future_month_day(base, month, day):
    """年の書かれていない「M月D日」は、会議日より前なら翌年とみなす。"""
    d = _safe_date(base.year, month, day)
    if d and d < base:
        d = _safe_date(base.year + 1, month, day)
    return d


def parse_due(text, base):
    if not text:
        return None
    t = text.replace(" ", "").replace("　", "")

    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", t)
    if m:
        return _safe_date(*map(_to_int, m.groups()))

    m = re.search(r"(\d{1,2})月(\d{1,2})日", t) or re.search(r"(\d{1,2})/(\d{1,2})", t)
    if m:
        return _future_month_day(base, *map(_to_int, m.groups()))

    m = re.search(r"(\d{1,2})月(末|中)", t)
    if m:
        month = _to_int(m.group(1))
        year = base.year + (1 if month < base.month else 0)
        return _month_end(year, month)

    if "今月" in t and ("末" in t or "中" in t):
        return _month_end(base.year, base.month)
    if "来月" in t and ("末" in t or "中" in t):
        return _month_end(*_add_months(base.year, base.month, 1))

    m = re.search(r"(今週|来週|再来週)(?:の)?([月火水木金土日])曜", t)
    if m:
        offset = {"今週": 0, "来週": 1, "再来週": 2}[m.group(1)]
        monday = base - timedelta(days=base.weekday())
        return monday + timedelta(weeks=offset, days=WEEKDAYS.index(m.group(2)))

    if re.search(r"(今週|来週|再来週)(中|末|いっぱい)", t):
        offset = {"今週": 0, "来週": 1, "再来週": 2}[re.search(r"今週|再来週|来週", t).group()]
        friday = base - timedelta(days=base.weekday()) + timedelta(days=4)
        return friday + timedelta(weeks=offset)

    m = re.search(r"([月火水木金土日])曜", t)
    if m:
        # 「金曜までに」だけなら、会議日の後に来る最初のその曜日
        ahead = (WEEKDAYS.index(m.group(1)) - base.weekday()) % DAYS_IN_WEEK or DAYS_IN_WEEK
        return base + timedelta(days=ahead)

    for word, days in (("明後日", 2), ("あさって", 2), ("明日", 1), ("あした", 1), ("今日", 0), ("本日", 0)):
        if word in t:
            return base + timedelta(days=days)

    m = re.search(r"(\d+)日(後|以内)", t)
    if m:
        return base + timedelta(days=_to_int(m.group(1)))

    m = re.search(r"(\d{1,2})日", t)
    if m:
        d = _safe_date(base.year, base.month, _to_int(m.group(1)))
        if d and d < base:
            d = _safe_date(*_add_months(base.year, base.month, 1), _to_int(m.group(1)))
        return d

    return None
