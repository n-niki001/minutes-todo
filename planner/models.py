from django.db import models


class Meeting(models.Model):
    title = models.CharField("タイトル", max_length=200)
    held_on = models.DateField("開催日")
    body = models.TextField("本文")
    summary = models.TextField("要約", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-held_on", "-id"]

    def __str__(self):
        return f"{self.held_on} {self.title}"


class Todo(models.Model):
    class Status(models.TextChoices):
        TODO = "todo", "未着手"
        DOING = "doing", "進行中"
        DONE = "done", "完了"

    title = models.CharField("タスク", max_length=200)
    assignee = models.CharField("担当者", max_length=100, blank=True)
    # 議事録に期限が書かれていないタスクもあるため空を許す
    due_date = models.DateField("期限", null=True, blank=True)
    status = models.CharField("状態", max_length=10, choices=Status, default=Status.TODO)
    memo = models.TextField("メモ", blank=True)
    meeting = models.ForeignKey(
        Meeting, verbose_name="議事録", null=True, blank=True,
        on_delete=models.CASCADE, related_name="todos",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # 期限なしは一覧の最後に回す
        ordering = [models.F("due_date").asc(nulls_last=True), "id"]

    def __str__(self):
        return self.title


class Event(models.Model):
    title = models.CharField("予定", max_length=200)
    start = models.DateTimeField("開始")
    end = models.DateTimeField("終了", null=True, blank=True)
    all_day = models.BooleanField("終日", default=False)
    memo = models.TextField("メモ", blank=True)

    class Meta:
        ordering = ["start"]

    def __str__(self):
        return self.title
