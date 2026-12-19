"""学習済みの自作 GPT でタスク名の続きを提案する。

PyTorch が無い・未学習の環境でもアプリ全体は動くよう、読み込みは初回の呼び出し時に行う。
"""
from django.conf import settings

from .vocab import BOS, EOS, Vocab

MAX_NEW_CHARS = 30
NUM_SUGGESTIONS = 3
# 同じ候補ばかり出たときに無限に引き直さないための上限
MAX_TRIES = 8

_cache = {"mtime": None, "model": None, "vocab": None}


class NotReady(Exception):
    pass


def _load():
    path = settings.AUTOCOMPLETE_WEIGHTS
    if not path.exists():
        raise NotReady("自作 LLM はまだ学習されていません（python manage.py train_autocomplete）。")
    mtime = path.stat().st_mtime
    if _cache["mtime"] != mtime:
        try:
            import torch

            from planner.gpt.model import GPTConfig, TinyGPT
        except ImportError as e:
            raise NotReady("PyTorch がインストールされていません。") from e
        ckpt = torch.load(path, map_location="cpu")
        model = TinyGPT(GPTConfig(**ckpt["config"]))
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        _cache.update(mtime=mtime, model=model, vocab=Vocab(ckpt["chars"]))
    return _cache["model"], _cache["vocab"]


def suggest(prefix):
    # 先に _load で PyTorch の有無を確かめ、無ければ NotReady にする
    model, vocab = _load()
    import torch

    ids = vocab.encode(BOS + prefix)
    if ids is None:
        return []
    suggestions = []
    for _ in range(MAX_TRIES):
        out = model.generate(torch.tensor([ids]), MAX_NEW_CHARS, vocab.stoi[EOS])
        text = vocab.decode(out[0].tolist()[1:])
        if text != prefix and text not in suggestions:
            suggestions.append(text)
        if len(suggestions) >= NUM_SUGGESTIONS:
            break
    return suggestions
