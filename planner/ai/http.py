import json
import time
import urllib.error
import urllib.request

from .base import AIError

# 混雑（503）や回数制限（429）は少し待てば通ることが多いので、自動で数回だけやり直す
RETRY_STATUSES = {429, 503}
MAX_RETRIES = 2
RETRY_WAIT_SEC = 3


# API キーが間違っている・使えないときに返る状態
AUTH_ERROR_STATUSES = {401, 403}
AUTH_ERROR_REASONS = {"API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_SERVICE_BLOCKED"}
# エラー本文を画面に出すときの最大文字数（API キーなどが長々と出ないように）
DETAIL_CHARS = 200


def _error_info(raw):
    """エラー応答の JSON から (説明文, 理由のコード) を取り出す。JSON でなければ本文の先頭を返す。"""
    try:
        error = json.loads(raw)["error"]
        reasons = {d.get("reason") for d in error.get("details", []) if isinstance(d, dict)}
        return str(error.get("message", ""))[:DETAIL_CHARS], reasons
    except (ValueError, KeyError, TypeError, AttributeError):
        return raw[:DETAIL_CHARS], set()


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
            detail, reasons = _error_info(e.read().decode("utf-8", errors="replace"))
            if e.code in AUTH_ERROR_STATUSES or reasons & AUTH_ERROR_REASONS:
                raise AIError("API キーが使えません。.env の GEMINI_API_KEY が正しいか確かめ、"
                              f"直したらサーバーを再起動してください。（HTTP {e.code}: {detail}）") from e
            if e.code in RETRY_STATUSES:
                raise AIError(f"AI が混雑しています（HTTP {e.code}）。時間をおくか、別の AI を選んでください。{detail}") from e
            raise AIError(f"AI が HTTP {e.code} を返しました: {detail}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise AIError(f"AI に接続できませんでした: {e}") from e
