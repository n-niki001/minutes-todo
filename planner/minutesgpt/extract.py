"""学習済みの自作 GPT で、会話の文字起こしから ToDo・予定を抜き出す。

PyTorch が無い・未学習の環境でもアプリ全体は動くよう、読み込みは初回の呼び出し時に行う。
"""
from django.conf import settings

from .data import window
from .vocab import BOS, EOS, SEP, Vocab

# 答え1行の最大文字数（これを超えたら打ち切る）
MAX_ANSWER_CHARS = 80
NONE_ANSWER = "なし"

_cache = {"mtime": None, "model": None, "vocab": None, "device": None}


class NotReady(Exception):
    pass


def _load():
    path = settings.MINUTESGPT_WEIGHTS
    if not path.exists():
        raise NotReady("自作 LLM はまだ学習されていません（python manage.py train_minutesgpt）。")
    mtime = path.stat().st_mtime
    if _cache["mtime"] != mtime:
        try:
            import torch

            from planner.tinygpt.model import GPTConfig, TinyGPT
        except ImportError as e:
            raise NotReady("PyTorch がインストールされていません。") from e
        device = "cuda" if torch.cuda.is_available() else "cpu"
        ckpt = torch.load(path, map_location="cpu")
        model = TinyGPT(GPTConfig(**ckpt["config"]))
        model.load_state_dict(ckpt["state_dict"])
        model.to(device).eval()
        _cache.update(mtime=mtime, model=model, vocab=Vocab(ckpt["chars"]), device=device)
    return _cache["model"], _cache["vocab"], _cache["device"]


def is_ready():
    try:
        _load()
    except NotReady:
        return False
    return True


def _answer(model, vocab, device, seen):
    """会話の一部を見せて、答えを1行生成する（毎回いちばん確からしい文字を選ぶ）。"""
    import torch

    block = model.cfg.block_size
    ids = vocab.encode(BOS + seen + SEP)
    # 答えを書く余白を残し、入りきらない古い部分は削る
    ids = ids[-(block - MAX_ANSWER_CHARS):]
    idx = torch.tensor([ids], device=device)
    eos = vocab.stoi[EOS]
    out = []
    with torch.no_grad():
        for _ in range(MAX_ANSWER_CHARS):
            logits, _ = model(idx[:, -block:])
            next_id = int(logits[0, -1].argmax())
            if next_id == eos:
                break
            out.append(next_id)
            idx = torch.cat([idx, torch.tensor([[next_id]], device=device)], dim=1)
    return vocab.decode(out)


def parse_answer(answer):
    """「T|担当|タスク|期限」「E|予定|日時|長さ」を辞書にする。形が崩れていれば捨てる。"""
    parts = answer.split("|")
    if parts[0] == "T" and len(parts) == 4 and parts[2]:
        return {"kind": "T", "assignee": parts[1], "title": parts[2], "due_text": parts[3]}
    if parts[0] == "E" and len(parts) == 4 and parts[1]:
        return {"kind": "E", "title": parts[1], "when_text": parts[2], "duration_text": parts[3]}
    return None


def extract_items(text):
    """文字起こし全体から、ToDo と予定の候補を見つけた順に返す（同じものは後の方を残す）。"""
    model, vocab, device = _load()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    found = {}
    for i in range(len(lines)):
        answer = _answer(model, vocab, device, "\n".join(window(lines, i)))
        item = None if answer == NONE_ANSWER else parse_answer(answer)
        if item:
            # 予定の日時変更などで同じものが何度も出たときは、後から出た方（新しい情報）を使う
            found.pop((item["kind"], item["title"]), None)
            found[(item["kind"], item["title"])] = item
    return list(found.values())
