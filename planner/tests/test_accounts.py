"""新規登録と、チームでの共有（他人のものが見えないこと）のテスト。"""
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import Meeting, Team, Todo
from .common import TUESDAY


class SignupTests(TestCase):
    def test_signup_logs_in_and_links_to_login(self):
        res = self.client.get(reverse("planner:signup"))
        self.assertContains(res, reverse("login"))
        res = self.client.post(reverse("planner:signup"), {
            "username": "newcomer", "password1": "a-long-pass-1234", "password2": "a-long-pass-1234",
        })
        self.assertRedirects(res, reverse("planner:calendar"))
        self.assertEqual(self.client.get(reverse("planner:calendar")).status_code, 200)

    def test_login_page_links_to_signup(self):
        self.assertContains(self.client.get(reverse("login")), reverse("planner:signup"))


@override_settings(MINUTESGPT_WEIGHTS=Path("does-not-exist") / "minutesgpt.pt")
class SharingTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("me", password="pass-for-test")
        self.other = User.objects.create_user("other", password="pass-for-test")
        self.client.force_login(self.me)

    def test_others_private_items_are_hidden(self):
        mine = Todo.objects.create(title="自分の", owner=self.me)
        theirs = Todo.objects.create(title="他人の", owner=self.other)
        meeting = Meeting.objects.create(title="他人の議事録", held_on=TUESDAY, body="x", owner=self.other)
        res = self.client.get(reverse("planner:todo_list"))
        self.assertContains(res, mine.title)
        self.assertNotContains(res, theirs.title)
        self.assertEqual(self.client.get(reverse("planner:todo_update", args=[theirs.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("planner:meeting_detail", args=[meeting.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("planner:todo_set_status", args=[theirs.pk]),
                                          {"status": "done"}).status_code, 404)

    def test_team_items_are_shared_but_only_owner_deletes(self):
        team = Team.objects.create(name="営業部")
        team.members.add(self.me, self.other)
        shared = Todo.objects.create(title="共有の", owner=self.other, team=team, due_date=TUESDAY)
        self.assertContains(self.client.get(reverse("planner:todo_list")), "共有の")
        feed = self.client.get(reverse("planner:calendar_feed")).json()
        self.assertEqual([i["extendedProps"]["team"] for i in feed], ["営業部"])
        res = self.client.get(reverse("planner:todo_update", args=[shared.pk]))
        self.assertEqual(res.status_code, 200)
        # 持ち主でなければ、削除と共有先の変更はできない
        self.assertNotContains(res, reverse("planner:todo_delete", args=[shared.pk]))
        self.assertNotIn("team", res.context["form"].fields)
        self.assertEqual(self.client.post(reverse("planner:todo_delete", args=[shared.pk])).status_code, 404)

    def test_meeting_list_counts_are_not_multiplied_by_members(self):
        team = Team.objects.create(name="営業部")
        team.members.add(self.me, self.other)
        meeting = Meeting.objects.create(title="定例", held_on=TUESDAY, body="x", owner=self.me, team=team)
        Todo.objects.create(title="a", owner=self.me, team=team, meeting=meeting)
        res = self.client.get(reverse("planner:meeting_list"))
        self.assertEqual([m.todo_count for m in res.context["object_list"]], [1])

    def test_create_join_and_leave_team(self):
        self.client.post(reverse("planner:team_create"), {"name": "企画"})
        team = Team.objects.get()
        self.assertEqual(list(team.members.all()), [self.me])

        self.client.force_login(self.other)
        res = self.client.post(reverse("planner:team_join"), {"invite_code": f" {team.invite_code.lower()} "})
        self.assertRedirects(res, reverse("planner:team_list"))
        self.assertEqual(team.members.count(), 2)
        res = self.client.post(reverse("planner:team_join"), {"invite_code": "NOSUCH00"})
        self.assertContains(res, "見つかりません")

        # 最後の1人が抜けたらチームは消え、共有していたものは持ち主だけのものに戻る
        todo = Todo.objects.create(title="共有の", owner=self.other, team=team)
        self.client.post(reverse("planner:team_leave", args=[team.pk]))
        self.client.force_login(self.me)
        self.client.post(reverse("planner:team_leave", args=[team.pk]))
        self.assertFalse(Team.objects.exists())
        todo.refresh_from_db()
        self.assertIsNone(todo.team)

    def test_new_items_get_owner_and_team(self):
        team = Team.objects.create(name="営業部")
        team.members.add(self.me)
        self.client.post(reverse("planner:todo_create"), {"title": "資料", "status": "todo", "team": team.pk})
        todo = Todo.objects.get()
        self.assertEqual((todo.owner, todo.team), (self.me, team))
        # 入っていないチームには共有できない
        other_team = Team.objects.create(name="よそ")
        res = self.client.post(reverse("planner:todo_create"), {"title": "x", "status": "todo", "team": other_team.pk})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Todo.objects.count(), 1)
