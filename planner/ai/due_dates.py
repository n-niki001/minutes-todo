"""「来週金曜」「11月末」などの期限や「金曜の18時から」などの日時の表現を、会議日を基準に変換する。

LLM は日付の計算を間違えやすいため、表現の抜き出しだけを LLM に任せ、計算はここで行う。
読めない表現は None を返し、確認画面で人が入力する。
"""
import calendar
import re
from datetime import date, datetime, time, timedelta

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


# ---- 予定の日時（「今週金曜の18時から1時間」など） ----

NOON = 12
MINUTES_IN_HOUR = 60
HALF_HOUR = 30
# 「時間」の「時」を時刻と取り違えないよう、直後が「間」のものは除く
_TIME_RE = re.compile(r"(午前|午後|夕方|夜)?(\d{1,2})(?:時(?!間)(半|(\d{1,2})分)?|:(\d{2}))")
_DURATION_RE = re.compile(r"(\d+)時間(半)?|(\d+)分(?:間|くらい|ほど|程度)")


def _time_at(m):
    period, hour, half, minute, colon_minute = m.groups()
    hour = _to_int(hour)
    if period in ("午後", "夕方", "夜") and hour < NOON:
        hour += NOON
    if half == "半":
        minutes = HALF_HOUR
    else:
        minutes = _to_int(minute or colon_minute or 0)
    try:
        return time(hour, minutes)
    except ValueError:
        return None


def parse_times(text):
    """文中の時刻を最大2つ（開始・終了）返す。「14時〜15時」「13:00-15:00」に対応。"""
    if not text:
        return []
    t = text.replace(" ", "").replace("　", "")
    times = [tm for tm in (_time_at(m) for m in _TIME_RE.finditer(t)) if tm]
    return times[:2]


def parse_duration(text):
    """「1時間」「2時間半」「30分くらい」を timedelta にする。読めなければ None。"""
    if not text:
        return None
    m = _DURATION_RE.search(text.replace(" ", "").replace("　", ""))
    if not m:
        return None
    hours, half, minutes = m.groups()
    if hours:
        return timedelta(hours=_to_int(hours), minutes=HALF_HOUR if half else 0)
    return timedelta(minutes=_to_int(minutes))


def parse_when(when_text, duration_text, base):
    """予定の日時の表現を (開始, 終了, 終日か) にする。日付が読めなければ開始は None。

    返す日時はタイムゾーンなし。保存時に Django が設定のタイムゾーン（Asia/Tokyo）として扱う。
    """
    day = parse_due(when_text, base)
    if day is None:
        return None, None, False
    times = parse_times(when_text)
    if not times:
        return datetime.combine(day, time.min), None, True
    start = datetime.combine(day, times[0])
    end = None
    if len(times) > 1 and times[1] > times[0]:
        end = datetime.combine(day, times[1])
    else:
        duration = parse_duration(duration_text) or parse_duration(when_text)
        if duration:
            end = start + duration
    return start, end, False
