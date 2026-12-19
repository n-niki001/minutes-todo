from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import JoinTeamForm, TeamForm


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
