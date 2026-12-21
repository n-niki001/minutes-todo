"""学習済みの自作 GPT の重みを読み込む部品（入力補完と minutesgpt の両方で使う）。

PyTorch が無い・未学習の環境でもアプリ全体は動くよう、読み込みは初回の呼び出し時に行う。
重みのファイルが学習し直しで更新されたら、次の呼び出しで読み直す。
"""


class NotReady(Exception):
    """モデルがまだ使えない（未学習、または PyTorch が入っていない）。"""


class WeightsLoader:
    def __init__(self, get_path, vocab_class, train_command, use_gpu=False):
        # 設定（settings）はテストで差し替えられるので、パスは呼び出しのたびに取り直す
        self.get_path = get_path
        self.vocab_class = vocab_class
        self.train_command = train_command
        self.use_gpu = use_gpu
        self._mtime = None
        self._loaded = None

    def load(self):
        """(model, vocab, device) を返す。使えなければ NotReady。"""
        path = self.get_path()
        if not path.exists():
            raise NotReady(f"自作 LLM はまだ学習されていません（python manage.py {self.train_command}）。")
        mtime = path.stat().st_mtime
        if self._mtime != mtime:
            try:
                import torch

                from .model import GPTConfig, TinyGPT
            except ImportError as e:
                raise NotReady("PyTorch がインストールされていません。") from e
            device = "cuda" if self.use_gpu and torch.cuda.is_available() else "cpu"
            ckpt = torch.load(path, map_location="cpu")
            model = TinyGPT(GPTConfig(**ckpt["config"]))
            model.load_state_dict(ckpt["state_dict"])
            model.to(device).eval()
            self._loaded = (model, self.vocab_class(ckpt["chars"]), device)
            self._mtime = mtime
        return self._loaded
