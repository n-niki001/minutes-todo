from datetime import timedelta

from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from ..forms import TodoForm
from ..models import Todo
from .mixins import CopyFromMixin, DeleteMessageMixin, FormPageMixin, OwnerOnlyMixin, date_param, drag_shift

# 期限が近いと見なす日数（一覧の色分けに使う）
DUE_SOON_DAYS = 3


def _wants_json(request):
    return "application/json" in request.headers.get("Accept", "")


class TodoListView(ListView):
    model = Todo
    template_name = "planner/todo_list.html"

    def get_queryset(self):
        status = self.request.GET.get("status", None)
        queryset = Todo.objects.visible_to(self.request.user).select_related("meeting", "team")

        if status == "all":
            return queryset
        if status in Todo.Status.values:
            return queryset.filter(status=status)
        # 何も選んでいないときは、やり残しだけを見せる
        return queryset.exclude(status=Todo.Status.DONE)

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
    # 戻り先はこのサイトの中だけにする（外部サイトへ飛ばされないように）
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        next_url = "planner:todo_list"
    return redirect(next_url)


# コピーした ToDo は、まだ手を付けていないものとして作り、議事録とのつながりも引き継がない
TODO_COPY_CHANGES = {"status": Todo.Status.TODO, "meeting": None}


class TodoCreateView(CopyFromMixin, FormPageMixin, CreateView):
    model = Todo
    form_class = TodoForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:todo_list")
    extra_context = {"heading": "ToDo を追加"}
    copy_changes = TODO_COPY_CHANGES
    copy_heading = "ToDo をコピーして追加"

    def get_initial(self):
        initial = super(TodoCreateView, self).get_initial()
        # カレンダーで日付をクリックして来たときは、その日を期限にする
        d = date_param(self.request.GET.get("date"))
        if d:
            initial["due_date"] = d
        return initial


class TodoUpdateView(FormPageMixin, UpdateView):
    model = Todo
    form_class = TodoForm
    template_name = "planner/form.html"
    success_url = reverse_lazy("planner:todo_list")
    extra_context = {"heading": "ToDo を編集"}
    delete_url_name = "planner:todo_delete"
    copy_create_url_name = "planner:todo_create"


@require_POST
def todo_copy(request, pk):
    """ToDo を、カレンダーで Ctrl を押しながらドラッグして離した日（または date の日）を期限にしてコピーする。"""
    todo = get_object_or_404(Todo.objects.visible_to(request.user).filter(due_date__isnull=False), pk=pk)
    shift = drag_shift(request, days_only=True, source_date=todo.due_date)
    if shift is None:
        return JsonResponse({"error": "移動先の日付が読めませんでした。"}, status=400)
    copy = todo.copy_for(request.user, due_date=todo.due_date + timedelta(days=shift.days), **TODO_COPY_CHANGES)
    copy.save()
    return JsonResponse({"title": copy.title, "date": copy.due_date.isoformat()})


class TodoDeleteView(OwnerOnlyMixin, DeleteMessageMixin, DeleteView):
    model = Todo
    template_name = "planner/confirm_delete.html"
    success_url = reverse_lazy("planner:todo_list")
