"""議事録から ToDo と予定を抽出する AI の切り替え口。

画面やビューはこのモジュールの関数だけを使い、どの AI が動いているかを意識しない。
"""
from django.conf import settings

from .base import AIError, Candidate, EventCandidate, ExtractResult
from .gemini import GeminiExtractor
from .selfmade import SelfMadeExtractor

__all__ = ["AIError", "Candidate", "EventCandidate", "ExtractResult", "engine_choices", "engine_options", "extract"]


def _extractors():
    return {
        "selfmade": SelfMadeExtractor(),
        "gemini": GeminiExtractor(settings.GEMINI_API_KEY, settings.GEMINI_MODEL, settings.AI_TIMEOUT_SEC),
    }


# 使えないときに、どうすれば使えるようになるか（画面の案内に出す）
HOW_TO_ENABLE = {
    "selfmade": "python manage.py train_minutesgpt で学習すると使えます",
    "gemini": ".env に GEMINI_API_KEY を設定してサーバーを再起動すると使えます",
}


def engine_choices():
    """フォームの入力チェック用。使える AI だけを返す。"""
    return [(key, ex.label) for key, ex in _extractors().items() if ex.available()]


def engine_options():
    """画面表示用。使えない AI も、どうすれば使えるかと一緒に返す。"""
    return [
        {"key": key, "label": ex.label, "available": ex.available(), "how_to_enable": HOW_TO_ENABLE[key]}
        for key, ex in _extractors().items()
    ]


def extract(engine, meeting_date, minutes):
    extractor = _extractors().get(engine)
    if extractor is None or not extractor.available():
        raise AIError(f"AI「{engine}」は使えません。")
    try:
        return extractor.extract(meeting_date, minutes)
    except AIError:
        raise
    except Exception as e:
        # 自作モデルの推論などで想定外の失敗をしても、画面では手入力に切り替えられるようにする
        raise AIError(f"抽出中にエラーが起きました: {e}") from e
