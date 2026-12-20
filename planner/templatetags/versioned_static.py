"""JS・CSS を直したあと、ブラウザが古いファイルをキャッシュから使い続けないようにするタグ。"""
import os

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def static_v(path):
    """{% static %} と同じ URL に、ファイルの更新時刻を ?v= で付ける。

    ファイルを直すと URL が変わるので、Ctrl+F5 を押さなくても新しいファイルが読み込まれる。
    """
    url = static(path)
    found = finders.find(path)
    if not found:
        return url
    return f"{url}?v={int(os.path.getmtime(found))}"
