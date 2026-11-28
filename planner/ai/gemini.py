from .base import SYSTEM_PROMPT, AIError, parse_response, user_prompt
from .http import post_json

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiExtractor:
    def __init__(self, api_key, model, timeout):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.label = f"Gemini（{model}）"

    def available(self):
        return bool(self.api_key)

    def ask_json(self, system_prompt, user_text, temperature=0):
        """指示と本文を渡し、JSON の文字列で答えを受け取る（抽出と、自作 LLM の学習データ作りで使う）。"""
        data = post_json(API_URL.format(model=self.model), {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
        }, self.timeout, headers={"x-goog-api-key": self.api_key})  # URL に載せるとログに残るためヘッダーで渡す
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as e:
            raise AIError("Gemini の応答に本文がありません。") from e

    def extract(self, meeting_date, minutes):
        return parse_response(self.ask_json(SYSTEM_PROMPT, user_prompt(meeting_date, minutes)), self.label)
