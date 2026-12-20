from datetime import datetime, time

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, UpdateView

from ..forms import EventForm
from ..models import Event
from .mixins import CopyFromMixin, DeleteMessageMixin, FormPageMixin, OwnerOnlyMixin, drag_shift

# カレンダーの日付から予定を作るときの開始時刻
DEFAULT_EVENT_HOUR = 9


class EventCreateView(CopyFromMixin, FormPageMixin, CreateView):
    model = Event
    form_class = EventForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:calendar")
    extra_context = {"heading": "予定を追加"}
    copy_heading = "予定をコピーして追加"

    def get_initial(self):
        initial = super(EventCreateView, self).get_initial()
        if not self.get_copy_source():
            d = parse_date(self.request.GET.get("date", "")) or timezone.localdate()
            initial["start"] = datetime.combine(d, time(DEFAULT_EVENT_HOUR))
        return initial


class EventUpdateView(FormPageMixin, UpdateView):
    model = Event
    form_class = EventForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:calendar")
    extra_context = {"heading": "予定を編集"}
    delete_url_name = "planner:event_delete"
    copy_create_url_name = "planner:event_create"


@require_POST
def event_copy(request, pk):
    """予定を、カレンダーで Ctrl を押しながらドラッグして離した日時（または date の日の同じ時刻）にコピーする。長さはそのまま。"""
    event = get_object_or_404(Event.objects.visible_to(request.user), pk=pk)
    shift = drag_shift(request, days_only=event.all_day, source_date=timezone.localtime(event.start).date())
    if shift is None:
        return JsonResponse({"error": "移動先の日時が読めませんでした。"}, status=400)
    copy = event.copy_for(request.user, start=event.start + shift, end=event.end + shift if event.end else None)
    copy.save()
    return JsonResponse({"title": copy.title, "date": timezone.localtime(copy.start).date().isoformat()})


class EventDeleteView(OwnerOnlyMixin, DeleteMessageMixin, DeleteView):
    model = Event
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:calendar")
