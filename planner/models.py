from django.db import models


class Meeting(models.Model):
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


class Todo(models.Model):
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
    meeting = models.ForeignKey(
        Meeting, verbose_name="議事録", null=True, blank=True,
        on_delete=models.CASCADE, related_name="todos",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ToDo"
        verbose_name_plural = "ToDo"
        # 期限なしは一覧の最後に回す
        ordering = [models.F("due_date").asc(nulls_last=True), "id"]

    def __str__(self):
        return self.title


class Event(models.Model):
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
