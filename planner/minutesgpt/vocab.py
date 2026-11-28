"""文字と番号の対応表。学習時に無かった文字は UNK に置き換えて、知らない文字があっても読めるようにする。"""

UNK = "\x01"  # 知らない文字
BOS = "\x02"  # 入力の始まり
SEP = "\x1f"  # 入力（会話）と出力（答え）の区切り
EOS = "\x03"  # 答えの終わり
SPECIALS = [UNK, BOS, SEP, EOS]


class Vocab:
    def __init__(self, chars):
        self.chars = list(chars)
        self.stoi = {c: i for i, c in enumerate(self.chars)}

    @classmethod
    def from_texts(cls, texts):
        return cls(SPECIALS + sorted(set("".join(texts)) - set(SPECIALS)))

    def __len__(self):
        return len(self.chars)

    def encode(self, text):
        unk = self.stoi[UNK]
        return [self.stoi.get(c, unk) for c in text]

    def decode(self, ids):
        return "".join(self.chars[i] for i in ids)
