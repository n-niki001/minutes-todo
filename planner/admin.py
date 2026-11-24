from django.contrib import admin

from .models import Event, Meeting, Todo

admin.site.register(Meeting)
admin.site.register(Todo)
admin.site.register(Event)
