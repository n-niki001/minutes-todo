from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.generic import CreateView

from ..forms import SignupForm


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
