from datetime import date, datetime, time

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from . import ai
from .forms import (
    CandidateFormSet,
    EventCandidateFormSet,
    EventForm,
    JoinTeamForm,
    MeetingForm,
    SignupForm,
    TeamForm,
    TodoForm,
)
from .models import Event, ExtractionFeedback, Meeting, Team, Todo
from .tinygpt import complete

# 期限が近いと見なす日数（一覧とカレンダーの色分けに使う）
DUE_SOON_DAYS = 3
# 補完を始める最小の文字数
MIN_COMPLETE_CHARS = 1
DEFAULT_EVENT_HOUR = 9

# カレンダーのツールチップに出すメモの最大文字数
TIP_MEMO_CHARS = 120


class VisibleMixin:
    """自分のものと、自分のチームに共有されたものだけを扱う（URL を直接打っても他人のものは 404 にする）。"""

    def get_queryset(self):
        return self.model.objects.visible_to(self.request.user)


class OwnerOnlyMixin:
    """削除は持ち主だけができる。"""

    def get_queryset(self):
        return self.model.objects.filter(owner=self.request.user)


class FormPageMixin(SuccessMessageMixin):
    """作成・編集画面の共通部分：共有先の選択肢、持ち主の記録、「戻る」の行き先、保存後のトースト通知。"""

    delete_url_name = None

    def get_queryset(self):
        return self.model.objects.visible_to(self.request.user)

    def get_form_kwargs(self):
        kwargs = super(FormPageMixin, self).get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        if not form.instance.pk:
            form.instance.owner = self.request.user
        return super(FormPageMixin, self).form_valid(form)

    def get_context_data(self, **kwargs):
        context = super(FormPageMixin, self).get_context_data(**kwargs)
        context["back_url"] = self.success_url
        obj = getattr(self, "object", None)
        if self.delete_url_name and obj and obj.owner_id == self.request.user.pk:
            context["delete_url"] = reverse(self.delete_url_name, args=[obj.pk])
        return context

    def get_success_message(self, cleaned_data):
        return f"「{self.object}」を保存しました。"


class DeleteMessageMixin:
    def form_valid(self, form):
        messages.success(self.request, f"「{self.object}」を削除しました。")
        return super().form_valid(form)


def _wants_json(request):
    return "application/json" in request.headers.get("Accept", "")


# ---- カレンダー ----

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


# ---- ToDo ----

class TodoListView(ListView):
    model = Todo
    template_name = "planner/todo_list.html"

    def get_queryset(self):
        """
        状態で絞り込む。request.GET.get('status', None) で status パラメータを取得し、
        all ならすべて、未着手・進行中・完了ならその状態だけ、指定がなければ未完了だけを返す。
        """
        status = self.request.GET.get("status", None)
        queryset = Todo.objects.visible_to(self.request.user).select_related("meeting", "team")

        if status == "all":
            return queryset
        elif status in Todo.Status.values:
            queryset = queryset.filter(status=status)
            return queryset
        else:
            queryset = queryset.exclude(status=Todo.Status.DONE)
            return queryset

    def get_context_data(self, **kwargs):
        context = super(TodoListView, self).get_context_data(**kwargs)
        today = timezone.localdate()
        for t in context["object_list"]:
            t.is_overdue = bool(t.due_date and t.due_date < today and t.status != Todo.Status.DONE)
            t.is_soon = bool(t.due_date and not t.is_overdue and (t.due_date - today).days <= DUE_SOON_DAYS
                             and t.status != Todo.Status.DONE)
            t.due_label = _due_label(t, today)
        counts = dict(Todo.objects.visible_to(self.request.user).values_list("status").annotate(n=Count("pk")))
        context["status_tabs"] = [(v, label, counts.get(v, 0)) for v, label in Todo.Status.choices]
        context["counts"] = {"open": sum(n for s, n in counts.items() if s != Todo.Status.DONE),
                         "all": sum(counts.values())}
        context["status_filter"] = self.request.GET.get("status", "")
        context["statuses"] = Todo.Status.choices
        return context


def _due_label(todo, today):
    """期限の横に添える「あと何日」などの短い説明。"""
    if not todo.due_date:
        return ""
    if todo.status == Todo.Status.DONE:
        return "完了"
    days = (todo.due_date - today).days
    if days < 0:
        return f"{-days}日超過"
    if days == 0:
        return "今日まで"
    if days == 1:
        return "明日まで"
    return f"あと{days}日"


@require_POST
def todo_set_status(request, pk):
    todo = get_object_or_404(Todo.objects.visible_to(request.user), pk=pk)
    status = request.POST.get("status")
    if status not in Todo.Status.values:
        if _wants_json(request):
            return JsonResponse({"error": "不正な状態です。"}, status=400)
        return redirect("planner:todo_list")
    todo.status = status
    todo.save(update_fields=["status"])
    # 一覧画面の JS からはページを再読み込みせずに状態を変えられるよう JSON で返す
    if _wants_json(request):
        return JsonResponse({"status": todo.status, "label": todo.get_status_display()})
    return redirect(request.POST.get("next") or "planner:todo_list")


class TodoCreateView(FormPageMixin, CreateView):
    model = Todo
    form_class = TodoForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:todo_list")
    extra_context = {"heading": "ToDo を追加"}

    def get_initial(self):
        # カレンダーで日付をクリックして来たときは、その日を期限にする
        d = parse_date(self.request.GET.get("date", ""))
        return {"due_date": d} if d else {}


class TodoUpdateView(FormPageMixin, UpdateView):
    model = Todo
    form_class = TodoForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:todo_list")
    extra_context = {"heading": "ToDo を編集"}
    delete_url_name = "planner:todo_delete"


class TodoDeleteView(OwnerOnlyMixin, DeleteMessageMixin, DeleteView):
    model = Todo
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:todo_list")


# ---- 予定 ----

class EventCreateView(FormPageMixin, CreateView):
    model = Event
    form_class = EventForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:calendar")
    extra_context = {"heading": "予定を追加"}

    def get_initial(self):
        d = parse_date(self.request.GET.get("date", "")) or timezone.localdate()
        return {"start": datetime.combine(d, time(DEFAULT_EVENT_HOUR))}


class EventUpdateView(FormPageMixin, UpdateView):
    model = Event
    form_class = EventForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:calendar")
    extra_context = {"heading": "予定を編集"}
    delete_url_name = "planner:event_delete"


class EventDeleteView(OwnerOnlyMixin, DeleteMessageMixin, DeleteView):
    model = Event
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:calendar")


# ---- 議事録 ----

class MeetingListView(VisibleMixin, ListView):
    model = Meeting
    template_name = "planner/meeting_list.html"

    def get_queryset(self):
        return super().get_queryset().select_related("team").annotate(todo_count=Count("todos"))


class MeetingDetailView(VisibleMixin, DetailView):
    model = Meeting
    template_name = "planner/meeting_detail.html"

    def get_context_data(self, **kwargs):
        context = super(MeetingDetailView, self).get_context_data(**kwargs)
        context["engines"] = ai.engine_options()
        context["is_owner"] = self.object.owner_id == self.request.user.pk
        return context


class MeetingDeleteView(OwnerOnlyMixin, DeleteMessageMixin, DeleteView):
    model = Meeting
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:meeting_list")


EVENT_PREFIX = "event"


def _session_key(meeting):
    return f"candidates-{meeting.pk}"


def _iso(value):
    return value.isoformat() if value else None


def _stored_candidates(request, meeting):
    """セッションに置いた候補を (ToDo 候補, 予定候補) で返す。"""
    stored = request.session.get(_session_key(meeting)) or {}
    if isinstance(stored, list):  # 予定に対応する前の形式
        stored = {"tasks": stored}
    return stored.get("tasks", []), stored.get("events", [])


def _run_extraction(request, meeting, engine, auto_title=False):
    """AI に抽出させ、候補をセッションに置く。失敗しても手入力で続けられるようにする。

    auto_title のときは、AI が付けたタイトルで仮のタイトルを置き換える。
    """
    try:
        result = ai.extract(engine, meeting.held_on, meeting.body)
    except ai.AIError as e:
        messages.error(request, f"AI による抽出に失敗しました。手入力で登録できます。（{e}）")
        request.session[_session_key(meeting)] = {"tasks": [], "events": []}
        return
    if result.notice:
        messages.info(request, result.notice)
    if result.summary:
        meeting.summary = result.summary
    if auto_title and result.title:
        meeting.title = result.title[:Meeting._meta.get_field("title").max_length]
    meeting.save(update_fields=["summary", "title"])
    request.session[_session_key(meeting)] = {
        # 確認画面で登録したときに、どの AI の結果を人が直したのかを記録するため
        "engine": engine,
        "tasks": [
            {"keep": True, "title": c.title, "assignee": c.assignee, "due_text": c.due_text,
             "due_date": _iso(c.due_date)}
            for c in result.candidates
        ],
        "events": [
            {"keep": True, "title": e.title, "when_text": e.when_text, "start": _iso(e.start),
             "end": _iso(e.end), "all_day": e.all_day}
            for e in result.events
        ],
    }
    messages.success(request, f"{result.engine_label} が ToDo {len(result.candidates)} 件・"
                              f"予定 {len(result.events)} 件を見つけました。")


def meeting_create(request):
    choices = ai.engine_choices()
    if request.method == "POST":
        form = MeetingForm(request.POST, request.FILES, user=request.user, engine_choices=choices)
        if form.is_valid():
            meeting = form.save(commit=False)
            meeting.owner = request.user
            meeting.body = form.cleaned_data["body"]
            auto_title = not meeting.title
            if auto_title:
                # AI が失敗してもタイトルが空にならないよう、仮の名前を入れておく
                meeting.title = f"{meeting.held_on:%Y/%m/%d} の会議"
            meeting.save()
            _run_extraction(request, meeting, form.cleaned_data["engine"], auto_title=auto_title)
            return redirect("planner:meeting_confirm", pk=meeting.pk)
    else:
        form = MeetingForm(user=request.user, engine_choices=choices, initial={"held_on": timezone.localdate()})
    return render(request, "planner/meeting_form.html",
                  {"form": form, "title_fields": [form["title"], form["held_on"]],
                   "unavailable_engines": [e for e in ai.engine_options() if not e["available"]]})


@require_POST
def meeting_extract(request, pk):
    meeting = get_object_or_404(Meeting.objects.visible_to(request.user), pk=pk)
    _run_extraction(request, meeting, request.POST.get("engine", ""))
    return redirect("planner:meeting_confirm", pk=meeting.pk)


def _save_feedback(request, meeting, formset, event_formset):
    """AI の答えと、人が直して登録した結果を残す（自作 LLM の学習データにする）。AI を使っていなければ残さない。"""
    stored = request.session.get(_session_key(meeting)) or {}
    if not isinstance(stored, dict) or not stored.get("engine"):
        return
    ExtractionFeedback.objects.create(
        meeting=meeting,
        engine=stored["engine"],
        transcript=meeting.body,
        ai_tasks=stored.get("tasks", []),
        ai_events=stored.get("events", []),
        final_tasks=[{"title": d["title"], "assignee": d.get("assignee", ""), "due_text": d.get("due_text", "")}
                     for d in formset.cleaned_data if d.get("keep") and d.get("title")],
        final_events=[{"title": d["title"], "when_text": d.get("when_text", "")}
                      for d in event_formset.cleaned_data if d.get("keep")],
    )


def meeting_confirm(request, pk):
    meeting = get_object_or_404(Meeting.objects.visible_to(request.user), pk=pk)
    if request.method == "POST":
        formset = CandidateFormSet(request.POST)
        event_formset = EventCandidateFormSet(request.POST, prefix=EVENT_PREFIX)
        if formset.is_valid() and event_formset.is_valid():
            with transaction.atomic():
                # 議事録と同じ共有先にする（チームの議事録から作った ToDo・予定は、チームの全員に見えるように）
                shared = {"owner": request.user, "team": meeting.team}
                todos = [Todo.objects.create(meeting=meeting, title=d["title"], assignee=d.get("assignee", ""),
                                             due_date=d.get("due_date"), **shared)
                         for d in formset.cleaned_data if d.get("keep") and d.get("title")]
                events = [Event.objects.create(title=d["title"], start=d["start"], end=d.get("end"),
                                               all_day=d.get("all_day", False),
                                               memo=f"議事録「{meeting.title}」から登録", **shared)
                          for d in event_formset.cleaned_data if d.get("keep")]
                _save_feedback(request, meeting, formset, event_formset)
            request.session.pop(_session_key(meeting), None)
            messages.success(request, f"ToDo {len(todos)} 件・予定 {len(events)} 件を登録しました。")
            return redirect("planner:meeting_detail", pk=meeting.pk)
    else:
        tasks, events = _stored_candidates(request, meeting)
        formset = CandidateFormSet(initial=[
            dict(c, due_date=date.fromisoformat(c["due_date"]) if c["due_date"] else None) for c in tasks
        ])
        event_formset = EventCandidateFormSet(prefix=EVENT_PREFIX, initial=[
            dict(e, start=datetime.fromisoformat(e["start"]) if e["start"] else None,
                 end=datetime.fromisoformat(e["end"]) if e["end"] else None)
            for e in events
        ])
    return render(request, "planner/meeting_confirm.html",
                  {"meeting": meeting, "formset": formset, "event_formset": event_formset})


# ---- 自作 LLM ----

def complete_api(request):
    q = request.GET.get("q", "")
    if len(q) < MIN_COMPLETE_CHARS:
        return JsonResponse({"ready": True, "suggestions": []})
    try:
        return JsonResponse({"ready": True, "suggestions": complete.suggest(q)})
    except complete.NotReady as e:
        return JsonResponse({"ready": False, "message": str(e), "suggestions": []})


# ---- アカウント・チーム ----

@method_decorator(login_not_required, name="dispatch")
class SignupView(CreateView):
    form_class = SignupForm
    template_name = "registration/signup.html"
    success_url = reverse_lazy("planner:calendar")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(self.success_url)
        return super(SignupView, self).dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super(SignupView, self).form_valid(form)
        # 登録したらそのまま使い始められるよう、ログインした状態にする
        login(self.request, self.object)
        messages.success(self.request, f"ようこそ、{self.object.get_username()} さん。アカウントを作成しました。")
        return response


def _render_teams(request, team_form=None, join_form=None):
    """チーム画面を出す。入力に誤りがあったときは、そのフォームをエラー付きで出し直す。"""
    return render(request, "planner/team_list.html", {
        "teams": request.user.teams.prefetch_related("members"),
        "team_form": team_form or TeamForm(),
        "join_form": join_form or JoinTeamForm(user=request.user),
    })


def team_list(request):
    return _render_teams(request)


@require_POST
def team_create(request):
    form = TeamForm(request.POST)
    if not form.is_valid():
        return _render_teams(request, team_form=form)
    team = form.save()
    team.members.add(request.user)
    messages.success(request, f"チーム「{team}」を作りました。招待コード {team.invite_code} を仲間に伝えてください。")
    return redirect("planner:team_list")


@require_POST
def team_join(request):
    form = JoinTeamForm(request.POST, user=request.user)
    if not form.is_valid():
        return _render_teams(request, join_form=form)
    form.team.members.add(request.user)
    messages.success(request, f"チーム「{form.team}」に参加しました。")
    return redirect("planner:team_list")


@require_POST
def team_leave(request, pk):
    team = get_object_or_404(request.user.teams, pk=pk)
    team.members.remove(request.user)
    if not team.members.exists():
        # 誰もいなくなったチームは消す。共有していたものは持ち主だけが見られる状態に戻る
        team.delete()
        messages.success(request, f"チーム「{team}」を抜けました。メンバーがいなくなったのでチームを削除しました。")
    else:
        messages.success(request, f"チーム「{team}」を抜けました。")
    return redirect("planner:team_list")
