from django.contrib import admin

from .models import Event, ExtractionFeedback, Meeting, Team, Todo

admin.site.register(Meeting)
admin.site.register(Todo)
admin.site.register(Event)
admin.site.register(Team)
# 自作 LLM の学習に使う修正記録を、管理画面から確認・削除できるようにする
admin.site.register(ExtractionFeedback)
