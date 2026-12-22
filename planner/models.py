import secrets

from django.conf import settings
from django.db import models

# 招待コードに使う文字（読み間違えやすい 0/O・1/I/L は除く）
INVITE_CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
INVITE_CODE_LENGTH = 8


def new_invite_code():
    return "".join(secrets.choice(INVITE_CODE_CHARS) for _ in range(INVITE_CODE_LENGTH))


class Team(models.Model):
    """ToDo・予定・議事録を共有する仲間。招待コードを入力した人がメンバーになる。"""

    name = models.CharField(verbose_name="チーム名", max_length=100)
    invite_code = models.CharField(verbose_name="招待コード", max_length=16, unique=True, default=new_invite_code)
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, verbose_name="メンバー", related_name="teams")
    created_at = models.DateTimeField(verbose_name="作成日時", auto_now_add=True)

    class Meta:
        verbose_name = "チーム"
        verbose_name_plural = "チーム"
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class SharedQuerySet(models.QuerySet):
    def visible_to(self, user):
        """自分のものと、自分が入っているチームに共有されたもの。

        チームのメンバーを JOIN すると行が人数分に増えて件数の集計がずれるため、サブクエリで絞る。
        """
        return self.filter(models.Q(owner=user) | models.Q(team__in=user.teams.all()))


class Shared(models.Model):
    """持ち主がいて、チームに共有できるもの（議事録・ToDo・予定）の共通部分。"""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="持ち主", on_delete=models.CASCADE,
                              related_name="+")
    # チームが無くなったら、持ち主だけが見られる状態に戻す
    team = models.ForeignKey(Team, verbose_name="共有先", null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")

    objects = SharedQuerySet.as_manager()

    # コピーで引き継がない項目（持ち主・共有先は、コピーした人に合わせて決め直す）
    COPY_EXCLUDE = {"id", "owner", "team", "created_at"}

    class Meta:
        abstract = True

    def copy_for(self, user, **changes):
        """user のものとして中身を写した、保存前の新しいオブジェクトを返す。changes で一部の値を変えられる。

        共有先は、コピーした人もそのチームのメンバーなら引き継ぎ、そうでなければ「自分だけ」にする。
        """
        values = {f.name: getattr(self, f.name) for f in self._meta.concrete_fields if f.name not in self.COPY_EXCLUDE}
        values.update(changes)
        in_team = self.team_id and user.teams.filter(pk=self.team_id).exists()
        return type(self)(owner=user, team=self.team if in_team else None, **values)


class Meeting(Shared):
    title = models.CharField(verbose_name="タイトル", max_length=200)
    held_on = models.DateField(verbose_name="開催日")
    body = models.TextField(verbose_name="本文")
    summary = models.TextField(verbose_name="要約", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "議事録"
        verbose_name_plural = "議事録"
        ordering = ["-held_on", "-id"]

    def __str__(self):
        return f"{self.held_on} {self.title}"


class Todo(Shared):
    class Status(models.TextChoices):
        TODO = "todo", "未着手"
        DOING = "doing", "進行中"
        DONE = "done", "完了"

    title = models.CharField(verbose_name="タスク", max_length=200)
    assignee = models.CharField(verbose_name="担当者", max_length=100, blank=True)
    # 議事録に期限が書かれていないタスクもあるため空を許す
    due_date = models.DateField(verbose_name="期限", null=True, blank=True)
    status = models.CharField(verbose_name="状態", max_length=10, choices=Status, default=Status.TODO)
    memo = models.TextField(verbose_name="メモ", blank=True)
    # 議事録を消しても ToDo は残す（チームの議事録なら、仲間が作った ToDo まで消えてしまうため）
    meeting = models.ForeignKey(
        Meeting, verbose_name="議事録", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="todos",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ToDo"
        verbose_name_plural = "ToDo"
        # 期限なしは一覧の最後に回す
        ordering = [models.F("due_date").asc(nulls_last=True), "id"]

    def __str__(self):
        return self.title


class Event(Shared):
    title = models.CharField(verbose_name="予定", max_length=200)
    start = models.DateTimeField(verbose_name="開始")
    end = models.DateTimeField(verbose_name="終了", null=True, blank=True)
    all_day = models.BooleanField(verbose_name="終日", default=False)
    memo = models.TextField(verbose_name="メモ", blank=True)

    class Meta:
        verbose_name = "予定"
        verbose_name_plural = "予定"
        ordering = ["start"]

    def __str__(self):
        return self.title


class ExtractionFeedback(models.Model):
    """AI の抽出結果と、確認画面で人が直して登録した結果の組。自作 LLM の学習データに使う。"""

    meeting = models.ForeignKey(Meeting, verbose_name="議事録", on_delete=models.CASCADE, related_name="feedbacks")
    engine = models.CharField(verbose_name="使った AI", max_length=30)
    transcript = models.TextField(verbose_name="会話の文字起こし")
    ai_tasks = models.JSONField(verbose_name="AI が出した ToDo", default=list)
    ai_events = models.JSONField(verbose_name="AI が出した予定", default=list)
    final_tasks = models.JSONField(verbose_name="登録した ToDo", default=list)
    final_events = models.JSONField(verbose_name="登録した予定", default=list)
    created_at = models.DateTimeField(verbose_name="登録日時", auto_now_add=True)

    class Meta:
        verbose_name = "抽出結果の修正記録"
        verbose_name_plural = "抽出結果の修正記録"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.meeting.title}（{self.engine}）"
