import time

from django.core.management.base import BaseCommand

from planner import ai
from planner.minutesgpt.evaluate import Score, held_on, load_sets, score


class Command(BaseCommand):
    help = "採点用の会話（planner/minutesgpt/eval）で、自作 LLM や Gemini の抽出結果を採点する"

    def add_arguments(self, parser):
        parser.add_argument("--engine", nargs="+", default=["selfmade"], help="採点する AI（selfmade / gemini）")
        parser.add_argument("--verbose", action="store_true", help="外れた項目も表示する")

    def handle(self, *args, engine, verbose, **options):
        sets = load_sets()
        for name in engine:
            total = Score(name)
            self.stdout.write(f"=== {name}")
            for eval_set in sets:
                start = time.perf_counter()
                try:
                    result = ai.extract(name, held_on(eval_set), eval_set["transcript"])
                except ai.AIError as e:
                    self.stdout.write(self.style.ERROR(f"  {eval_set['name']}: 失敗 {e}"))
                    continue
                s = score(eval_set, result)
                total.add(s)
                self.stdout.write(f"  {self._line(s)}  {time.perf_counter() - start:.0f}s")
                if verbose:
                    for miss in s.misses:
                        self.stdout.write(f"      - {miss}")
            self.stdout.write(self.style.SUCCESS(f"  {self._line(total, '合計')}"))

    @staticmethod
    def _line(s, label=None):
        return (f"{label or s.name:<10} ToDo {s.tasks_found}/{s.tasks_total}（期限 {s.tasks_due_ok}）  "
                f"予定 {s.events_found}/{s.events_total}（日時 {s.events_time_ok}）  余計 {s.extra}")
