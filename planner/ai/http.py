import json
import urllib.error
import urllib.request

from .base import AIError


def post_json(url, body, timeout, headers=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        # API キーなどが含まれないよう、本文は先頭だけ出す
        detail = e.read().decode("utf-8", errors="replace")[:200]
        raise AIError(f"AI が HTTP {e.code} を返しました: {detail}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise AIError(f"AI に接続できませんでした: {e}") from e
