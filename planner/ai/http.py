import json
import time
import urllib.error
import urllib.request

from .base import AIError

# 混雑（503）や回数制限（429）は少し待てば通ることが多いので、自動で数回だけやり直す
RETRY_STATUSES = {429, 503}
MAX_RETRIES = 2
RETRY_WAIT_SEC = 3


def post_json(url, body, timeout, headers=None):
    data = json.dumps(body).encode("utf-8")
    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            if e.code in RETRY_STATUSES and attempt < MAX_RETRIES:
                time.sleep(RETRY_WAIT_SEC * (attempt + 1))
                continue
            # API キーなどが含まれないよう、本文は先頭だけ出す
            detail = e.read().decode("utf-8", errors="replace")[:200]
            if e.code in RETRY_STATUSES:
                raise AIError(f"AI が混雑しています（HTTP {e.code}）。時間をおくか、別の AI を選んでください。{detail}") from e
            raise AIError(f"AI が HTTP {e.code} を返しました: {detail}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise AIError(f"AI に接続できませんでした: {e}") from e
