from django import forms

from .models import Event, Meeting, Todo

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
DATETIME_INPUT = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class TodoForm(forms.ModelForm):
    class Meta:
        model = Todo
        fields = ["title", "assignee", "due_date", "status", "memo"]
        widgets = {
            "title": forms.TextInput(attrs={"autocomplete": "off", "data-complete": "1"}),
            "due_date": DATE_INPUT,
            "memo": forms.Textarea(attrs={"rows": 3}),
        }


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ["title", "start", "end", "all_day", "memo"]
        widgets = {
            "start": DATETIME_INPUT,
            "end": DATETIME_INPUT,
            "memo": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start"), cleaned.get("end")
        if start and end and end < start:
            self.add_error("end", "終了は開始より後にしてください。")
        return cleaned


class MeetingForm(forms.ModelForm):
    # 貼り付けの代わりに .txt から本文を読み込めるようにする
    upload = forms.FileField(label=".txt から読み込む", required=False,
                             widget=forms.FileInput(attrs={"accept": ".txt,text/plain", "class": "visually-hidden"}))
    engine = forms.ChoiceField(label="使う AI", widget=forms.RadioSelect)

    class Meta:
        model = Meeting
        fields = ["title", "held_on", "body"]
        widgets = {
            "held_on": DATE_INPUT,
            "body": forms.Textarea(attrs={"rows": 12, "placeholder": "会議の文字起こしや議事録をそのまま貼り付けてください"}),
        }

    def __init__(self, *args, engine_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["body"].required = False
        self.fields["title"].required = False
        self.fields["title"].help_text = "空欄なら AI が会話の内容から付けます。"
        self.fields["engine"].choices = engine_choices
        if engine_choices:
            self.fields["engine"].initial = engine_choices[0][0]

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get("upload")
        if upload:
            raw = upload.read()
            try:
                # Windows のメモ帳で保存された Shift_JIS も読めるようにする
                cleaned["body"] = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                cleaned["body"] = raw.decode("cp932", errors="replace")
        if not cleaned.get("body", "").strip():
            self.add_error("body", "本文を貼り付けるか、.txt を選んでください。")
        return cleaned


class CandidateForm(forms.Form):
    """AI が抽出したタスク候補を、保存前に確認・修正するためのフォーム。"""

    keep = forms.BooleanField(label="保存", required=False, initial=True)
    title = forms.CharField(label="タスク", max_length=200, required=False,
                            widget=forms.TextInput(attrs={"autocomplete": "off", "data-complete": "1"}))
    assignee = forms.CharField(label="担当者", max_length=100, required=False)
    due_text = forms.CharField(label="期限（原文）", max_length=100, required=False,
                               widget=forms.TextInput(attrs={"readonly": True}))
    due_date = forms.DateField(label="期限", required=False, widget=DATE_INPUT)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("keep") and not cleaned.get("title"):
            self.add_error("title", "保存するタスクには名前が必要です。")
        return cleaned


CandidateFormSet = forms.formset_factory(CandidateForm, extra=1)


class EventCandidateForm(forms.Form):
    """AI が抽出した予定の候補を、カレンダーに登録する前に確認・修正するためのフォーム。"""

    keep = forms.BooleanField(label="登録", required=False, initial=True)
    title = forms.CharField(label="予定", max_length=200, required=False)
    when_text = forms.CharField(label="日時（会話の表現）", max_length=100, required=False,
                                widget=forms.TextInput(attrs={"readonly": True}))
    start = forms.DateTimeField(label="開始", required=False, widget=DATETIME_INPUT)
    end = forms.DateTimeField(label="終了", required=False, widget=DATETIME_INPUT)
    all_day = forms.BooleanField(label="終日", required=False)

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("keep"):
            return cleaned
        if not cleaned.get("title"):
            self.add_error("title", "登録する予定には名前が必要です。")
        if not cleaned.get("start"):
            self.add_error("start", "開始日時を入れてください。")
        start, end = cleaned.get("start"), cleaned.get("end")
        if start and end and end < start:
            self.add_error("end", "終了は開始より後にしてください。")
        return cleaned


# 予定は会話に出たときだけ並べればよいので空行は付けず、必要なら画面の「行を追加」で増やす
EventCandidateFormSet = forms.formset_factory(EventCandidateForm, extra=0)
