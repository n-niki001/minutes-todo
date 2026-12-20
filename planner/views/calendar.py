from datetime import datetime, time

from django.db.models import Q
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.generic import TemplateView

from ..models import Event, Todo

# カレンダーのツールチップに出すメモの最大文字数
TIP_MEMO_CHARS = 120
# 「過去の予定から追加」に並べる件数
PAST_ITEMS_LIMIT = 20


class CalendarView(TemplateView):
    """カレンダー画面を表示する（予定・ToDo は JS が calendar_feed から読み込む）"""
    template_name = "planner/calendar.html"


def _parse_range_bound(value):
    """FullCalendar が送る start/end（日時または日付）を日付にする。"""
    if not value:
        return None
    dt = parse_datetime(value)
    return dt.date() if dt else parse_date(value[:10])


def calendar_feed(request):
    start = _parse_range_bound(request.GET.get("start"))
    end = _parse_range_bound(request.GET.get("end"))
    todos = Todo.objects.visible_to(request.user).filter(due_date__isnull=False).select_related("meeting", "team")
    events = Event.objects.visible_to(request.user).select_related("team")
    if start and end:
        todos = todos.filter(due_date__gte=start, due_date__lt=end)
        start_dt = timezone.make_aware(datetime.combine(start, time.min))
        end_dt = timezone.make_aware(datetime.combine(end, time.min))
        # 表示範囲の前から続いている予定も出す
        events = events.filter(Q(start__gte=start_dt) | Q(end__gte=start_dt), start__lt=end_dt)

    items = []
    for t in todos:
        who = f"（{t.assignee}）" if t.assignee else ""
        items.append({
            "id": f"todo-{t.pk}",
            "title": f"{t.title}{who}",
            "start": t.due_date.isoformat(),
            "allDay": True,
            "url": reverse("planner:todo_update", args=[t.pk]),
            "copyUrl": reverse("planner:todo_copy", args=[t.pk]),
            # 色は CSS の配色（--st-todo など）で付ける。ここでは種類だけ渡す
            "classNames": [f"st-{t.status}"],
            # ツールチップ用の詳細（表示は JS 側で textContent に入れる）
            "extendedProps": {
                "kind": "todo", "name": t.title, "status": t.get_status_display(), "colorKey": t.status,
                "team": t.team.name if t.team else "",
                "done": t.status == Todo.Status.DONE,
                "assignee": t.assignee, "meeting": t.meeting.title if t.meeting else "",
                "memo": t.memo[:TIP_MEMO_CHARS],
            },
        })
    for e in events:
        items.append({
            "id": f"event-{e.pk}",
            "title": e.title,
            "start": timezone.localtime(e.start).date().isoformat() if e.all_day else timezone.localtime(e.start).isoformat(),
            "end": timezone.localtime(e.end).isoformat() if e.end and not e.all_day else None,
            "allDay": e.all_day,
            "url": reverse("planner:event_update", args=[e.pk]),
            "copyUrl": reverse("planner:event_copy", args=[e.pk]),
            "classNames": ["st-event"],
            "extendedProps": {"kind": "event", "name": e.title, "colorKey": "event",
                              "team": e.team.name if e.team else "", "memo": e.memo[:TIP_MEMO_CHARS]},
        })
    return JsonResponse(items, safe=False)


def _latest_unique(queryset, limit):
    """新しい順の queryset から、同じ名前のものは最新の1件だけにして limit 件まで取る。

    Ctrl＋ドラッグで毎週コピーした定例などが、一覧に何件も並ばないようにする。
    """
    seen = set()
    for obj in queryset.iterator():
        if obj.title in seen:
            continue
        seen.add(obj.title)
        yield obj
        if len(seen) >= limit:
            return


def past_items(request):
    """「過去の予定から追加」用に、今日までの予定・ToDo を日付の新しい順に返す（q で名前を絞り込む）。

    同じ名前の予定（ToDo）は、いちばん新しい1件だけにする。
    """
    q = request.GET.get("q", "").strip()
    today = timezone.localdate()
    events = Event.objects.visible_to(request.user).filter(start__date__lte=today).order_by("-start")
    todos = Todo.objects.visible_to(request.user).filter(due_date__lte=today).order_by("-due_date", "-pk")
    if q:
        events = events.filter(title__icontains=q)
        todos = todos.filter(title__icontains=q)
    items = [{
        "kind": "event",
        "title": e.title,
        "date": timezone.localtime(e.start).date().isoformat(),
        "time": "" if e.all_day else timezone.localtime(e.start).strftime("%H:%M"),
        "copyUrl": reverse("planner:event_copy", args=[e.pk]),
    } for e in _latest_unique(events, PAST_ITEMS_LIMIT)] + [{
        "kind": "todo",
        "title": t.title,
        "date": t.due_date.isoformat(),
        "time": "",
        "copyUrl": reverse("planner:todo_copy", args=[t.pk]),
    } for t in _latest_unique(todos, PAST_ITEMS_LIMIT)]
    items.sort(key=lambda item: (item["date"], item["time"]), reverse=True)
    return JsonResponse({"items": items[:PAST_ITEMS_LIMIT]})
