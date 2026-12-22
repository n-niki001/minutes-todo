"""学習済みの自作 GPT でタスク名の続きを提案する。"""
from django.conf import settings

from planner.gpt.loader import NotReady, WeightsLoader

from .vocab import BOS, EOS, Vocab

__all__ = ["NotReady", "suggest"]

MAX_NEW_CHARS = 30
NUM_SUGGESTIONS = 3
# 同じ候補ばかり出たときに無限に引き直さないための上限
MAX_TRIES = 8

_loader = WeightsLoader(lambda: settings.AUTOCOMPLETE_WEIGHTS, Vocab, "train_autocomplete")


def suggest(prefix):
    # 先に読み込みで PyTorch の有無を確かめ、無ければ NotReady にする
    model, vocab, _ = _loader.load()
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
