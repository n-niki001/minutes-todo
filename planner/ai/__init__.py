"""議事録から ToDo と予定を抽出する AI の切り替え口。

画面やビューはこのモジュールの関数だけを使い、どの AI が動いているかを意識しない。
"""
from django.conf import settings

from .base import AIError, Candidate, EventCandidate, ExtractResult
from .gemini import GeminiExtractor
from .ollama import OllamaExtractor
from .openai_compat import OpenAICompatExtractor

__all__ = ["AIError", "Candidate", "EventCandidate", "ExtractResult", "engine_choices", "engine_options", "extract"]


def _extractors():
    return {
        "ollama": OllamaExtractor(settings.OLLAMA_URL, settings.OLLAMA_MODEL, settings.AI_TIMEOUT_SEC),
        "gemini": GeminiExtractor(settings.GEMINI_API_KEY, settings.GEMINI_MODEL, settings.AI_TIMEOUT_SEC),
        "groq": OpenAICompatExtractor("Groq", settings.GROQ_URL, settings.GROQ_API_KEY, settings.GROQ_MODEL,
                                      settings.AI_TIMEOUT_SEC),
        "openrouter": OpenAICompatExtractor("OpenRouter", settings.OPENROUTER_URL, settings.OPENROUTER_API_KEY,
                                            settings.OPENROUTER_MODEL, settings.AI_TIMEOUT_SEC),
    }


# 使えるようにするために .env に入れる設定の名前（画面の案内に出す）
KEY_SETTINGS = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


def engine_choices():
    """フォームの入力チェック用。使える AI だけを返す。"""
    return [(key, ex.label) for key, ex in _extractors().items() if ex.available()]


def engine_options():
    """画面表示用。使えない AI も、何を設定すれば使えるかと一緒に返す。"""
    return [
        {"key": key, "label": ex.label, "available": ex.available(), "setting": KEY_SETTINGS.get(key, "")}
        for key, ex in _extractors().items()
    ]


def extract(engine, meeting_date, minutes):
    extractor = _extractors().get(engine)
    if extractor is None or not extractor.available():
        raise AIError(f"AI「{engine}」は使えません。")
    return extractor.extract(meeting_date, minutes)
