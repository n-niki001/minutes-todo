"""議事録から ToDo と予定を抽出する AI の切り替え口。

画面やビューはこのモジュールの関数だけを使い、どの AI が動いているかを意識しない。
"""
from django.conf import settings

from .base import AIError, Candidate, EventCandidate, ExtractResult
from .gemini import GeminiExtractor
from .ollama import OllamaExtractor

__all__ = ["AIError", "Candidate", "EventCandidate", "ExtractResult", "engine_choices", "extract"]


def _extractors():
    return {
        "ollama": OllamaExtractor(settings.OLLAMA_URL, settings.OLLAMA_MODEL, settings.AI_TIMEOUT_SEC),
        "gemini": GeminiExtractor(settings.GEMINI_API_KEY, settings.GEMINI_MODEL, settings.AI_TIMEOUT_SEC),
    }


def engine_choices():
    """画面のラジオボタン用。使えない AI は選択肢に出さない。"""
    return [(key, ex.label) for key, ex in _extractors().items() if ex.available()]


def extract(engine, meeting_date, minutes):
    extractor = _extractors().get(engine)
    if extractor is None or not extractor.available():
        raise AIError(f"AI「{engine}」は使えません。")
    return extractor.extract(meeting_date, minutes)
