import json
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from planner.ai import AIError
from planner.ai.gemini import GeminiExtractor
from planner.minutesgpt.distill import SYSTEM_PROMPT, parse_dialogue, user_prompt

# 無料枠の「1分あたりの回数」に当たりにくいよう、1回ごとに少し間を空ける
WAIT_SEC = 4
# 会話を毎回ちがうものにするため、ある程度ランダムに書かせる
TEMPERATURE = 1.0


class Command(BaseCommand):
    help = "Gemini に会話と正解を作らせ、自作 LLM の学習データとして data/distill/gemini.jsonl に追記する"

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=30, help="作る会話の数（= Gemini を呼ぶ回数）")

    def handle(self, *args, count, **options):
        gemini = GeminiExtractor(settings.GEMINI_API_KEY, settings.GEMINI_MODEL, settings.AI_TIMEOUT_SEC)
        if not gemini.available():
            raise CommandError(".env に GEMINI_API_KEY を設定してください。")
        path = settings.DISTILL_DATA
        path.parent.mkdir(parents=True, exist_ok=True)

        saved = 0
        for i in range(1, count + 1):
            try:
                dialogue = parse_dialogue(gemini.ask_json(SYSTEM_PROMPT, user_prompt(), TEMPERATURE))
            except AIError as e:
                # 混雑や回数制限が続くときは、そこまでの分を残して止める
                self.stdout.write(self.style.ERROR(f"{i}/{count} 失敗したので止めます: {e}"))
                break
            if dialogue is None:
                self.stdout.write(f"{i}/{count} 形が崩れていたので捨てました")
            else:
                lines, answers = dialogue
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"lines": lines, "answers": answers}, ensure_ascii=False) + "\n")
                saved += 1
                items = sum(1 for a in answers if a != "なし")
                self.stdout.write(f"{i}/{count} {len(lines)} 行（ToDo・予定 {items} 件）")
            time.sleep(WAIT_SEC)
        self.stdout.write(self.style.SUCCESS(f"{saved} 本を保存しました: {path}"))
