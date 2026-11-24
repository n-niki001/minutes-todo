"""OpenAI 互換の Chat Completions API（Groq、OpenRouter など）で抽出する。

接続先 URL・API キー・モデル名だけが違うので、1つのクラスを設定で使い分ける。
"""
from .base import RESPONSE_SCHEMA, SYSTEM_PROMPT, AIError, parse_response, user_prompt
from .http import post_json

SCHEMA_NAME = "meeting_extraction"


class OpenAICompatExtractor:
    def __init__(self, service, url, api_key, model, timeout):
        self.url = url
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.label = f"{service}（{model}）"

    def available(self):
        return bool(self.api_key)

    def extract(self, meeting_date, minutes):
        data = post_json(self.url, {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt(meeting_date, minutes)},
            ],
            # strict にすると全項目必須・additionalProperties 禁止など対応モデルが狭まるため、
            # ベストエフォートで指定し、形が崩れたときは parse_response 側で扱う
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": SCHEMA_NAME, "strict": False, "schema": RESPONSE_SCHEMA},
            },
        }, self.timeout, headers={"Authorization": f"Bearer {self.api_key}"})
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise AIError(f"{self.label} の応答に本文がありません。") from e
        if not text:
            raise AIError(f"{self.label} の応答が空でした。")
        return parse_response(text, self.label)
