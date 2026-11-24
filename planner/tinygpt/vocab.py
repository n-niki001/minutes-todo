BOS = "\x02"  # 文の始まり
EOS = "\n"  # 文の終わり


class Vocab:
    def __init__(self, chars):
        self.chars = list(chars)
        self.stoi = {c: i for i, c in enumerate(self.chars)}

    @classmethod
    def from_texts(cls, texts):
        return cls([BOS, EOS] + sorted(set("".join(texts)) - {BOS, EOS}))

    def __len__(self):
        return len(self.chars)

    def encode(self, text):
        """学習時に無かった文字を含む場合は None（補完できない）。"""
        try:
            return [self.stoi[c] for c in text]
        except KeyError:
            return None

    def decode(self, ids):
        return "".join(self.chars[i] for i in ids)
