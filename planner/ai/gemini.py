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

    def extract(self, meeting_date, minutes):
        data = post_json(API_URL.format(model=self.model), {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt(meeting_date, minutes)}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }, self.timeout, headers={"x-goog-api-key": self.api_key})  # URL に載せるとログに残るためヘッダーで渡す
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as e:
            raise AIError("Gemini の応答に本文がありません。") from e
        return parse_response(text, meeting_date, self.label)
