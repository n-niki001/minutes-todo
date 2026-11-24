from datetime import date, datetime, time

from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from . import ai
from .forms import CandidateFormSet, EventForm, MeetingForm, TodoForm
from .models import Event, Meeting, Todo
from .tinygpt import complete

# 期限が近いと見なす日数（一覧とカレンダーの色分けに使う）
DUE_SOON_DAYS = 3
# 補完を始める最小の文字数
MIN_COMPLETE_CHARS = 1
DEFAULT_EVENT_HOUR = 9

STATUS_COLORS = {"todo": "#d9480f", "doing": "#1971c2", "done": "#868e96"}
EVENT_COLOR = "#2b8a3e"


# ---- カレンダー ----

def calendar_view(request):
    return render(request, "planner/calendar.html")


def _parse_range_bound(value):
    """FullCalendar が送る start/end（日時または日付）を日付にする。"""
    if not value:
        return None
    dt = parse_datetime(value)
    return dt.date() if dt else parse_date(value[:10])


def calendar_feed(request):
    start = _parse_range_bound(request.GET.get("start"))
    end = _parse_range_bound(request.GET.get("end"))
    todos = Todo.objects.filter(due_date__isnull=False)
    events = Event.objects.all()
    if start and end:
        todos = todos.filter(due_date__gte=start, due_date__lt=end)
        start_dt = timezone.make_aware(datetime.combine(start, time.min))
        end_dt = timezone.make_aware(datetime.combine(end, time.min))
        # 表示範囲の前から続いている予定も出す
        events = events.filter(Q(start__gte=start_dt) | Q(end__gte=start_dt), start__lt=end_dt)

    items = []
    for t in todos:
        mark = "✔" if t.status == Todo.Status.DONE else "☐"
        who = f"（{t.assignee}）" if t.assignee else ""
        items.append({
            "id": f"todo-{t.pk}",
            "title": f"{mark} {t.title}{who}",
            "start": t.due_date.isoformat(),
            "allDay": True,
            "url": reverse("planner:todo_update", args=[t.pk]),
            "color": STATUS_COLORS[t.status],
        })
    for e in events:
        items.append({
            "id": f"event-{e.pk}",
            "title": e.title,
            "start": timezone.localtime(e.start).date().isoformat() if e.all_day else timezone.localtime(e.start).isoformat(),
            "end": timezone.localtime(e.end).isoformat() if e.end and not e.all_day else None,
            "allDay": e.all_day,
            "url": reverse("planner:event_update", args=[e.pk]),
            "color": EVENT_COLOR,
        })
    return JsonResponse(items, safe=False)


# ---- ToDo ----

class TodoListView(ListView):
    model = Todo
    template_name = "planner/todo_list.html"

    def get_queryset(self):
        qs = super().get_queryset().select_related("meeting")
        status = self.request.GET.get("status")
        if status in Todo.Status.values:
            qs = qs.filter(status=status)
        elif status != "all":
            qs = qs.exclude(status=Todo.Status.DONE)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        today = timezone.localdate()
        for t in ctx["object_list"]:
            t.is_overdue = bool(t.due_date and t.due_date < today and t.status != Todo.Status.DONE)
            t.is_soon = bool(t.due_date and not t.is_overdue and (t.due_date - today).days <= DUE_SOON_DAYS
                             and t.status != Todo.Status.DONE)
        ctx["status_filter"] = self.request.GET.get("status", "")
        ctx["statuses"] = Todo.Status.choices
        return ctx


@require_POST
def todo_set_status(request, pk):
    todo = get_object_or_404(Todo, pk=pk)
    status = request.POST.get("status")
    if status in Todo.Status.values:
        todo.status = status
        todo.save(update_fields=["status"])
    return redirect(request.POST.get("next") or "planner:todo_list")


class TodoCreateView(CreateView):
    model = Todo
    form_class = TodoForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:todo_list")
    extra_context = {"heading": "ToDo を追加"}

    def get_initial(self):
        # カレンダーで日付をクリックして来たときは、その日を期限にする
        d = parse_date(self.request.GET.get("date", ""))
        return {"due_date": d} if d else {}


class TodoUpdateView(UpdateView):
    model = Todo
    form_class = TodoForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:todo_list")
    extra_context = {"heading": "ToDo を編集"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["delete_url"] = reverse("planner:todo_delete", args=[self.object.pk])
        return ctx


class TodoDeleteView(DeleteView):
    model = Todo
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:todo_list")


# ---- 予定 ----

class EventCreateView(CreateView):
    model = Event
    form_class = EventForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:calendar")
    extra_context = {"heading": "予定を追加"}

    def get_initial(self):
        d = parse_date(self.request.GET.get("date", "")) or timezone.localdate()
        return {"start": datetime.combine(d, time(DEFAULT_EVENT_HOUR))}


class EventUpdateView(UpdateView):
    model = Event
    form_class = EventForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:calendar")
    extra_context = {"heading": "予定を編集"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["delete_url"] = reverse("planner:event_delete", args=[self.object.pk])
        return ctx


class EventDeleteView(DeleteView):
    model = Event
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:calendar")


# ---- 議事録 ----

class MeetingListView(ListView):
    model = Meeting
    template_name = "planner/meeting_list.html"


class MeetingDetailView(DetailView):
    model = Meeting
    template_name = "planner/meeting_detail.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["engines"] = ai.engine_choices()
        return ctx


class MeetingDeleteView(DeleteView):
    model = Meeting
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:meeting_list")


def _session_key(meeting):
    return f"candidates-{meeting.pk}"


def _run_extraction(request, meeting, engine):
    """AI に抽出させ、候補をセッションに置く。失敗しても手入力で続けられるようにする。"""
    try:
        result = ai.extract(engine, meeting.held_on, meeting.body)
    except ai.AIError as e:
        messages.error(request, f"AI による抽出に失敗しました。手入力で登録できます。（{e}）")
        request.session[_session_key(meeting)] = []
        return
    if result.summary:
        meeting.summary = result.summary
        meeting.save(update_fields=["summary"])
    request.session[_session_key(meeting)] = [
        {"keep": True, "title": c.title, "assignee": c.assignee, "due_text": c.due_text,
         "due_date": c.due_date.isoformat() if c.due_date else None}
        for c in result.candidates
    ]
    messages.success(request, f"{result.engine_label} が {len(result.candidates)} 件のタスクを見つけました。")


def meeting_create(request):
    choices = ai.engine_choices()
    if request.method == "POST":
        form = MeetingForm(request.POST, request.FILES, engine_choices=choices)
        if form.is_valid():
            meeting = form.save(commit=False)
            meeting.body = form.cleaned_data["body"]
            meeting.save()
            _run_extraction(request, meeting, form.cleaned_data["engine"])
            return redirect("planner:meeting_confirm", pk=meeting.pk)
    else:
        form = MeetingForm(engine_choices=choices, initial={"held_on": timezone.localdate()})
    return render(request, "planner/meeting_form.html", {"form": form})


@require_POST
def meeting_extract(request, pk):
    meeting = get_object_or_404(Meeting, pk=pk)
    _run_extraction(request, meeting, request.POST.get("engine", ""))
    return redirect("planner:meeting_confirm", pk=meeting.pk)


def meeting_confirm(request, pk):
    meeting = get_object_or_404(Meeting, pk=pk)
    key = _session_key(meeting)
    if request.method == "POST":
        formset = CandidateFormSet(request.POST)
        if formset.is_valid():
            created = 0
            for data in formset.cleaned_data:
                if data.get("keep") and data.get("title"):
                    Todo.objects.create(meeting=meeting, title=data["title"],
                                        assignee=data.get("assignee", ""), due_date=data.get("due_date"))
                    created += 1
            request.session.pop(key, None)
            messages.success(request, f"{created} 件の ToDo を保存しました。")
            return redirect("planner:meeting_detail", pk=meeting.pk)
    else:
        initial = [dict(c, due_date=date.fromisoformat(c["due_date"]) if c["due_date"] else None)
                   for c in request.session.get(key, [])]
        formset = CandidateFormSet(initial=initial)
    return render(request, "planner/meeting_confirm.html", {"meeting": meeting, "formset": formset})


# ---- 自作 LLM ----

def complete_api(request):
    q = request.GET.get("q", "")
    if len(q) < MIN_COMPLETE_CHARS:
        return JsonResponse({"ready": True, "suggestions": []})
    try:
        return JsonResponse({"ready": True, "suggestions": complete.suggest(q)})
    except complete.NotReady as e:
        return JsonResponse({"ready": False, "message": str(e), "suggestions": []})
