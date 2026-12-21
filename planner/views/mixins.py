"""一覧・作成・編集・削除の画面で共通に使う部品。"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.dateparse import parse_date, parse_datetime


def date_param(value):
    """URL やフォームで受け取った日付（日時でもよい）を date にする。読めなければ None。

    2026-02-30 のように形は正しくても存在しない日付は、Django の parse_date が ValueError を出すため、
    ここで受け止めてエラー画面（500）にしない。
    """
    if not value:
        return None
    try:
        dt = parse_datetime(value)
        return dt.date() if dt else parse_date(value[:10])
    except ValueError:
        return None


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
    # 編集画面に「コピーして新規作成」を出すときの、作成画面の URL 名
    copy_create_url_name = None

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
        if self.copy_create_url_name and obj:
            context["copy_url"] = f"{reverse(self.copy_create_url_name)}?copy={obj.pk}"
        return context

    def get_success_message(self, cleaned_data):
        return f"「{self.object}」を保存しました。"


class CopyFromMixin:
    """作成画面に ?copy=<番号> で来たら、その予定・ToDo の中身を入れた状態で開く（日付などを直して保存する）。"""

    # コピーのときに変える値（ToDo の状態を未着手に戻す、など）
    copy_changes = {}
    copy_heading = ""

    def get_copy_source(self):
        if not hasattr(self, "_copy_source"):
            pk = self.request.GET.get("copy", "")
            self._copy_source = (get_object_or_404(self.model.objects.visible_to(self.request.user), pk=pk)
                                 if pk.isdigit() else None)
        return self._copy_source

    def get_initial(self):
        initial = super(CopyFromMixin, self).get_initial()
        source = self.get_copy_source()
        if source:
            copied = source.copy_for(self.request.user, **self.copy_changes)
            initial.update(model_to_dict(copied, fields=self.form_class._meta.fields))
        return initial

    def get_context_data(self, **kwargs):
        context = super(CopyFromMixin, self).get_context_data(**kwargs)
        source = self.get_copy_source()
        if source:
            context["heading"] = self.copy_heading
            context["copied_from"] = source
        return context


def drag_shift(request, days_only, source_date):
    """コピー先までのずれを読む。読めなければ None。

    date（コピー先の日付）が来たら、source_date からの日数だけずらす（時刻はそのまま）。
    来なければ、カレンダーでドラッグした分のずれ（FullCalendar の delta）を使う。
    終日の予定や ToDo は日付だけを動かすので、時刻のずれは使わない。
    """
    if "date" in request.POST:
        target = date_param(request.POST["date"])
        return timedelta(days=(target - source_date).days) if target else None
    try:
        days = int(request.POST.get("days", ""))
        ms = 0 if days_only else int(request.POST.get("milliseconds", "0"))
    except ValueError:
        return None
    return timedelta(days=days, milliseconds=ms)


class DeleteMessageMixin:
    def form_valid(self, form):
        messages.success(self.request, f"「{self.object}」を削除しました。")
        return super(DeleteMessageMixin, self).form_valid(form)
