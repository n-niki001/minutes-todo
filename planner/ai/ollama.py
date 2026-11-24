from .base import RESPONSE_SCHEMA, SYSTEM_PROMPT, AIError, parse_response, user_prompt
from .http import post_json


class OllamaExtractor:
    def __init__(self, base_url, model, timeout):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.label = f"Ollama（{model}）"

    def available(self):
        # 起動しているかは呼ぶまで分からないので常に選択肢に出し、失敗は画面で知らせる
        return True

    def extract(self, meeting_date, minutes):
        data = post_json(f"{self.base_url}/api/chat", {
            "model": self.model,
            "stream": False,
            # qwen3.5 は思考モードだと遅くなるため切る
            "think": False,
            "format": RESPONSE_SCHEMA,
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt(meeting_date, minutes)},
            ],
        }, self.timeout)
        try:
            text = data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise AIError("Ollama の応答に本文がありません。") from e
        return parse_response(text, meeting_date, self.label)
