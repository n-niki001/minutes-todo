from datetime import datetime, time

from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.generic import CreateView, DeleteView, UpdateView

from ..forms import EventForm
from ..models import Event
from .mixins import DeleteMessageMixin, FormPageMixin, OwnerOnlyMixin

# カレンダーの日付から予定を作るときの開始時刻
DEFAULT_EVENT_HOUR = 9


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
