"""一覧・作成・編集・削除の画面で共通に使う部品。"""
from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse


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
