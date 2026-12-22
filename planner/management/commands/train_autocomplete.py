import random
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from planner.models import Todo
from planner.autocomplete.corpus import task_names
from planner.autocomplete.vocab import BOS, EOS, Vocab

LOG_EVERY = 100


class Command(BaseCommand):
    help = "タスク名の入力補完に使う自作 GPT を学習し、models/autocomplete.pt に保存する"

    def add_arguments(self, parser):
        parser.add_argument("--steps", type=int, default=1500)
        parser.add_argument("--batch", type=int, default=64)
        parser.add_argument("--lr", type=float, default=1e-3)
        parser.add_argument("--seed", type=int, default=0)

    def handle(self, *args, steps, batch, lr, seed, **options):
        import torch

        from planner.gpt.model import GPTConfig, TinyGPT

        random.seed(seed)
        torch.manual_seed(seed)
        device = "cuda" if torch.cuda.is_available() else "cpu"

        texts = task_names() + list(Todo.objects.values_list("title", flat=True))
        texts = [t.strip() for t in texts if t.strip()]
        vocab = Vocab.from_texts(texts)
        cfg = GPTConfig(vocab_size=len(vocab))
        self.stdout.write(f"学習データ: {len(texts)} 件 / 文字の種類: {len(vocab)} / 装置: {device}")

        # 1件ずつ「BOS + タスク名 + EOS」にし、block_size に収まらない分は切る
        seqs = [vocab.encode(BOS + t + EOS)[: cfg.block_size + 1] for t in texts]
        model = TinyGPT(cfg).to(device)
        opt = torch.optim.AdamW(model.parameters(), lr=lr)
        n_params = sum(p.numel() for p in model.parameters())
        self.stdout.write(f"パラメータ数: {n_params:,}")

        start = time.perf_counter()
        model.train()
        for step in range(1, steps + 1):
            x, y = self._batch(random.sample(seqs, min(batch, len(seqs))), device)
            _, loss = model(x, y)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            if step % LOG_EVERY == 0 or step == 1:
                self.stdout.write(f"step {step:5d}  loss {loss.item():.3f}")

        path = settings.AUTOCOMPLETE_WEIGHTS
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"config": cfg.to_dict(), "state_dict": model.cpu().state_dict(),
                    "chars": vocab.chars}, path)
        elapsed = time.perf_counter() - start
        self.stdout.write(self.style.SUCCESS(f"保存しました: {path}（{elapsed:.0f} 秒）"))

    @staticmethod
    def _batch(seqs, device):
        import torch

        width = max(len(s) for s in seqs) - 1
        x = torch.zeros(len(seqs), width, dtype=torch.long)
        # 文の長さが違うので、足りない部分は損失の計算から外す（-1）
        y = torch.full((len(seqs), width), -1, dtype=torch.long)
        for i, s in enumerate(seqs):
            x[i, : len(s) - 1] = torch.tensor(s[:-1])
            y[i, : len(s) - 1] = torch.tensor(s[1:])
        return x.to(device), y.to(device)
