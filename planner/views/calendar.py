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
            "classNames": ["st-event"],
            "extendedProps": {"kind": "event", "name": e.title, "colorKey": "event",
                              "team": e.team.name if e.team else "", "memo": e.memo[:TIP_MEMO_CHARS]},
        })
    return JsonResponse(items, safe=False)
