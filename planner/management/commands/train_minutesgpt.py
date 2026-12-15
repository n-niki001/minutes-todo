import random
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from planner.minutesgpt.data import examples_from_labeled, make_examples
from planner.minutesgpt.sources import distilled_dialogues, feedback_dialogues
from planner.minutesgpt.vocab import BOS, EOS, SEP, Vocab

LOG_EVERY = 200
# 会話4行＋答えが収まる長さ（テンプレートは最大 170 文字ほど、Gemini の会話は1行が長めなので余裕を持たせる）
BLOCK_SIZE = 256


class Command(BaseCommand):
    help = "議事録から ToDo・予定を抜き出す自作 GPT を学習し、models/minutesgpt.pt に保存する"

    def add_arguments(self, parser):
        parser.add_argument("--dialogues", type=int, default=8000, help="生成する会議の数")
        parser.add_argument("--steps", type=int, default=6000)
        parser.add_argument("--batch", type=int, default=64)
        parser.add_argument("--lr", type=float, default=6e-4)
        parser.add_argument("--seed", type=int, default=0)
        # テンプレートの会話に比べて数が少ないので、何回分かくり返して混ぜ、学習で埋もれないようにする
        parser.add_argument("--distill-repeat", type=int, default=5, help="Gemini に作らせた会話をくり返す回数")
        parser.add_argument("--feedback-repeat", type=int, default=30, help="人が直した結果をくり返す回数")
        # 教え方を変えたときの効果を比べられるよう、使う Gemini の会話の本数をそろえられるようにする
        parser.add_argument("--distill-limit", type=int, default=None, help="使う Gemini の会話を先頭から何本までにするか")

    def handle(self, *args, dialogues, steps, batch, lr, seed, distill_repeat, feedback_repeat, distill_limit,
               **options):
        import torch

        from planner.tinygpt.model import GPTConfig, TinyGPT

        random.seed(seed)
        torch.manual_seed(seed)
        device = "cuda" if torch.cuda.is_available() else "cpu"

        examples = make_examples(dialogues)
        n_template = len(examples)
        distilled = distilled_dialogues()[:distill_limit]
        feedback = feedback_dialogues()
        # くり返すたびに「なし」の行の選び方が変わるよう、毎回作り直す
        for _ in range(distill_repeat):
            for lines, answers in distilled:
                examples += examples_from_labeled(lines, answers)
        n_distill = len(examples) - n_template
        for _ in range(feedback_repeat):
            for lines, answers in feedback:
                examples += examples_from_labeled(lines, answers)
        self.stdout.write(f"テンプレート: {n_template} 件 / Gemini の会話 {len(distilled)} 本から: {n_distill} 件 / "
                          f"人が直した結果 {len(feedback)} 本から: {len(examples) - n_template - n_distill} 件")
        # 学習の進み具合を、学習に使っていない会話で測る
        random.shuffle(examples)
        n_val = len(examples) // 20
        val, train = examples[:n_val], examples[n_val:]
        vocab = Vocab.from_texts(s + t for s, t in examples)
        cfg = GPTConfig(vocab_size=len(vocab), block_size=BLOCK_SIZE, n_embd=192, n_head=6, n_layer=6)
        self.stdout.write(f"学習データ: {len(train)} 件 / 検証データ: {len(val)} 件 / "
                          f"文字の種類: {len(vocab)} / 装置: {device}")

        train_seqs = [self._encode(vocab, s, t) for s, t in train]
        val_seqs = [self._encode(vocab, s, t) for s, t in val]
        model = TinyGPT(cfg).to(device)
        opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
        # 後半ほど学習率を下げて、細かく合わせ込む
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps)
        self.stdout.write(f"パラメータ数: {sum(p.numel() for p in model.parameters()):,}")

        start = time.perf_counter()
        for step in range(1, steps + 1):
            model.train()
            x, y = self._batch(random.sample(train_seqs, batch), device)
            _, loss = model(x, y)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            if step % LOG_EVERY == 0 or step == 1:
                self.stdout.write(f"step {step:5d}  loss {loss.item():.3f}  "
                                  f"val {self._val_loss(model, val_seqs, batch, device):.3f}  "
                                  f"{time.perf_counter() - start:.0f}s")

        path = settings.MINUTESGPT_WEIGHTS
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"config": cfg.to_dict(), "state_dict": model.cpu().state_dict(), "chars": vocab.chars}, path)
        self.stdout.write(self.style.SUCCESS(f"保存しました: {path}（{time.perf_counter() - start:.0f} 秒）"))

    @staticmethod
    def _encode(vocab, seen, answer):
        """入力部分は損失に含めず、答えの部分だけを当てさせるため、答えの開始位置も返す。"""
        prompt = vocab.encode(BOS + seen + SEP)
        ids = prompt + vocab.encode(answer + EOS)
        # 長すぎる会話は古い行（先頭）から削る
        overflow = len(ids) - (BLOCK_SIZE + 1)
        if overflow > 0:
            ids = ids[:1] + ids[1 + overflow:]
            prompt = prompt[:1] + prompt[1 + overflow:]
        return ids, len(prompt)

    @staticmethod
    def _batch(seqs, device):
        import torch

        width = max(len(ids) for ids, _ in seqs) - 1
        x = torch.zeros(len(seqs), width, dtype=torch.long)
        y = torch.full((len(seqs), width), -1, dtype=torch.long)
        for i, (ids, answer_start) in enumerate(seqs):
            x[i, : len(ids) - 1] = torch.tensor(ids[:-1])
            # 答えの部分（SEP の次の文字から EOS まで）だけを正解として扱い、会話の部分は -1 で除外する
            y[i, answer_start - 1: len(ids) - 1] = torch.tensor(ids[answer_start:])
        return x.to(device), y.to(device)

    def _val_loss(self, model, seqs, batch, device):
        import torch

        model.eval()
        with torch.no_grad():
            x, y = self._batch(seqs[:batch * 4], device)
            _, loss = model(x, y)
        return loss.item()
