from datetime import date, datetime

from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import DeleteView, DetailView, ListView

from .. import ai
from ..forms import CandidateFormSet, EventCandidateFormSet, MeetingForm
from ..models import Event, ExtractionFeedback, Meeting, Todo
from .mixins import DeleteMessageMixin, OwnerOnlyMixin, VisibleMixin


class MeetingListView(VisibleMixin, ListView):
    model = Meeting
    template_name = "planner/meeting_list.html"

    def get_queryset(self):
        return super(MeetingListView, self).get_queryset().select_related("team").annotate(todo_count=Count("todos"))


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
