"""学習用の「会話の文字起こし」と「正解」の組をテンプレートで作る。

モデルには会話を数行ずつ見せ、最後の行で決まった ToDo・予定を次の形の文字列で答えさせる。
  ToDo : T|担当者|タスク名|期限の言い方
  予定 : E|予定名|日時の言い方|長さの言い方
  なし : なし
話題（「会議A」など）が見えている行の中で出てきたときだけ、タスク名・予定名の先頭に「会議A：」を付ける。
"""
import random

NAMES = ["佐藤", "鈴木", "高橋", "田中", "伊藤", "渡辺", "山本", "中村", "小林", "加藤",
         "吉田", "山田", "佐々木", "山口", "松本", "井上", "木村", "林", "清水", "斎藤"]
TOPICS = ["会議A", "会議B", "会議C", "会議D", "会議E", "展示会の件", "経費精算の件",
          "新商品の件", "採用の件", "システム更新の件", "研修の件", "予算の件"]

# 動詞は「言い切り」「て形」「ます形」を持たせ、会話の言い回しとタスク名の両方を作れるようにする
VERBS = [
    ("出す", "出して", "出します"), ("作る", "作って", "作ります"), ("作成する", "作成して", "作成します"),
    ("確認する", "確認して", "確認します"), ("送る", "送って", "送ります"), ("まとめる", "まとめて", "まとめます"),
    ("仕上げる", "仕上げて", "仕上げます"), ("共有する", "共有して", "共有します"),
    ("手配する", "手配して", "手配します"), ("調べる", "調べて", "調べます"), ("決める", "決めて", "決めます"),
    ("予約する", "予約して", "予約します"), ("準備する", "準備して", "準備します"),
    ("修正する", "修正して", "修正します"), ("見直す", "見直して", "見直します"),
    ("集計する", "集計して", "集計します"), ("発注する", "発注して", "発注します"),
    ("提出する", "提出して", "提出します"), ("更新する", "更新して", "更新します"),
]
OBJECTS = [
    "資料", "見積書", "議事録", "企画書", "チラシ", "予算案", "報告書", "スケジュール", "提案書",
    "アンケート", "契約書", "マニュアル", "発表資料", "請求書", "日程表", "コピー案", "デザインの初稿",
    "勘定科目の対応表", "テスト環境のアカウント", "競合の価格一覧", "試作のラフ案", "材料費の概算",
    "参加アンケート", "面接の日程", "会場のレイアウト", "備品リスト", "サンプル", "議題",
    "会議室", "案内メール", "発注書", "研修資料", "アンケート結果", "店の予約", "移行データ",
]
WEEKDAYS = ["月", "火", "水", "木", "金"]
EVENTS = ["主催者との最終確認", "定例", "工場の担当者との顔合わせ", "ベンダーとの操作確認会", "打ち合わせ",
          "面談", "社内説明会", "キックオフ", "レビュー会", "顧客訪問", "忘年会", "勉強会", "全体定例",
          "進捗確認", "面接", "現地確認", "リハーサル", "振り返り会"]
DURATIONS = ["1時間くらい", "2時間くらい", "30分ほど", "1時間半くらい", "1時間", "2時間"]
CHATTER = [
    "それにしても今日寒くないですか？", "朝、車のフロントガラス凍ってましたよ。", "もう冬ですね。",
    "昨日の雨すごかったですね。", "駅前のラーメン屋、新しくなってましたよ。", "え、そうなんですか。",
    "うちの子が風邪ひいちゃって。", "お大事に。", "週末どこか行きました？", "ずっと家でゴロゴロしてました笑",
    "最近忙しいですね。", "コーヒー買ってきます。", "あ、画面共有できてます？", "見えてます。",
    "音声途切れてませんか？", "大丈夫です。", "経費で落ちます？", "落ちます笑", "なるほど。", "了解です。",
    "はい。", "ありがとうございます。", "助かります。", "そうですね。", "いいと思います。",
    "ちょっと待ってください。", "すみません、遅れました。", "お疲れさまです。", "じゃあ始めましょうか。",
    "今日は話すこと多いので、さくっといきましょう。", "引っ越しの段ボールが足りなくて。",
    "年末は忙しくなりそうですね。", "新しいPC、動作速いですよ。", "お昼何にします？",
]


def _deadline():
    """期限の言い方。タスクの期限として会話に出てくる形を作る。"""
    w = random.choice(WEEKDAYS)
    m, d, h = random.randint(1, 12), random.randint(1, 28), random.randint(9, 18)
    base = random.choice([
        "明日", "明後日", "今日中", "今週中", "来週中", f"今週の{w}曜", f"来週の{w}曜", f"再来週の{w}曜",
        f"{w}曜", f"{m}月{d}日", f"{m}月{d}日の{h}時", "月末", "今月末", "来月末", "年内",
        f"{random.randint(2, 5)}日以内", "次回の定例",
    ])
    if base in ("今日中", "今週中", "来週中") or base.endswith("以内"):
        suffix = random.choice(["", "に", "には"])
    elif base == "年内":
        suffix = random.choice(["に", "には", "中に"])
    else:
        suffix = random.choice(["まで", "までに", "までには"])
    return base + suffix


def _when():
    """予定の日時の言い方。"""
    w = random.choice(WEEKDAYS)
    m, d = random.randint(1, 12), random.randint(1, 28)
    h = random.randint(9, 19)
    day = random.choice([f"今週の{w}曜", f"今週の{w}曜日", f"来週の{w}曜", f"来週{w}曜", f"再来週の{w}曜",
                         f"{m}月{d}日", "明日", "明後日", f"{w}曜"])
    time = random.choice([f"{h}時から", f"{h}時半から", f"{h}時から{h + 1}時", f"{h}時から{h + 1}時半", f"{h}時"])
    return f"{day}の{time}"


def _task():
    """(タスク名, 会話の中での言い方の部品) を返す。"""
    obj = random.choice(OBJECTS)
    base, te, masu = random.choice(VERBS)
    return f"{obj}を{base}", obj, te, masu


def _task_segment(topic):
    """ToDo が決まる数行の会話と、決まった行の正解を返す。"""
    title, obj, te, masu = _task()
    name = random.choice(NAMES)
    due = _deadline()
    lead = f"{topic}の" if topic and random.random() < 0.3 else ""
    pattern = random.randrange(7)
    if pattern == 0:  # 1行で依頼と期限
        lines = [f"{name}さん、{lead}{obj}、{due}{te}もらえますか。"]
    elif pattern == 1:  # 依頼 → 期限つきで返事
        lines = [f"{name}さん、{lead}{obj}を{te}もらえます？", f"はい、{due}{masu}。"]
    elif pattern == 2:  # 依頼 → 返事 → 期限を聞く → 期限
        lines = [f"{lead}{obj}なんですけど、{name}さん、お願いできます？", "はい、やります。",
                 "いつまでにいけそうですか？", f"{due}{masu}。"]
    elif pattern == 3:  # 本人が名乗らずに引き受ける（担当者は分からない）
        lines = [f"{lead}{obj}って誰が{masu[:-2]}ます？", f"あ、私がやっときます。{due}。"]
        name = ""
    elif pattern == 4:  # 全員へのお願い
        lines = [f"あとみんな、{lead}{obj}を{te}ください。{due}。"]
        name = "全員"
    elif pattern == 5:  # 担当者が自分から言う
        lines = [f"{lead}{obj}は{name}さんの担当でしたよね。", f"はい、{due}{masu}。"]
    else:  # 期限なし
        due = random.choice(["なるべく早めに", "できるだけ早く", "時間のあるときに"])
        lines = [f"{name}さん、{lead}{obj}、{due}{te}おいてもらえますか。", "わかりました。"]
        return lines, [None, ("T", name, title, due)]
    return lines, [None] * (len(lines) - 1) + [("T", name, title, due)]


def _event_segment(topic):
    """予定が決まる数行の会話と、決まった行の正解を返す。引っかけ（過去・未定）も混ぜる。"""
    event = random.choice(EVENTS)
    when = _when()
    lead = f"{topic}の" if topic and random.random() < 0.5 else ""
    dur = random.choice(DURATIONS)
    pattern = random.randrange(7)
    if pattern == 0:
        return [f"{lead}{event}、{when}で決まりました。"], [("E", event, when, "")]
    if pattern == 1:
        return ([f"{lead}{event}って、いつでしたっけ？", f"{when}です。{dur}って言われてます。"],
                [None, ("E", event, when, dur)])
    if pattern == 2:  # 日時の変更（変更後だけが正解）
        new_when = _when()
        return ([f"{lead}{event}、{when}って言ってたじゃないですか。", "はい。",
                 f"先方の都合で、{new_when}に変更になりました。"],
                [None, None, ("E", event, new_when, "")])
    if pattern == 3:
        return [f"じゃあ次回の{event}は{when}で。お疲れさまでした。"], [("E", f"次回の{event}", when, "")]
    if pattern == 4:  # 過去の会議（予定ではない）
        w = random.choice(WEEKDAYS)
        return [f"先週の{w}曜日にやった{lead}{event}で、方向性は決まりましたよね。", "そうですね。"], [None, None]
    if pattern == 5:  # 日程が未定（予定ではない）
        return [f"{lead}{event}の日程は、まだ先方と調整中で未定です。"], [None]
    return [f"{lead}{event}は{when}、{dur}の予定です。"], [("E", event, when, dur)]


def make_dialogue(n_segments=None):
    """1回分の会議の文字起こし（行のリスト）と、各行の正解（None か項目のタプル）を作る。"""
    lines, answers = [], []
    for _ in range(n_segments or random.randint(4, 10)):
        r = random.random()
        if r < 0.25:
            seg_lines = [random.choice(CHATTER) for _ in range(random.randint(1, 3))]
            seg_answers = [None] * len(seg_lines)
        else:
            topic = random.choice(TOPICS) if random.random() < 0.6 else None
            if topic and random.random() < 0.5:
                # 「次、会議Bの件。」のように話題を切り替える行を先に入れる
                lines.append(random.choice([f"次、{topic}。", f"じゃあ{topic}から。", f"続いて{topic}について。"]))
                answers.append(None)
            maker = _task_segment if r < 0.7 else _event_segment
            seg_lines, seg_answers = maker(topic)
        lines += seg_lines
        answers += seg_answers
    return lines, answers


WINDOW_LINES = 4


def window(lines, i):
    """i 行目の答えを出すときにモデルへ見せる部分（直前の数行と i 行目）。"""
    return lines[max(0, i - WINDOW_LINES + 1): i + 1]


def format_answer(answer, seen_text):
    """正解のタプルを、モデルに出力させる1行の文字列にする。"""
    if answer is None:
        return "なし"
    kind, *fields = answer
    # 見えている範囲で話題名が出ていれば、タスク名・予定名の頭に付ける
    topic = next((t for t in TOPICS if t in seen_text), None)
    if kind == "T":
        name, title, due = fields
        if topic:
            title = f"{topic.removesuffix('の件')}：{title}"
        return f"T|{name}|{title}|{due}"
    title, when, dur = fields
    if topic:
        title = f"{topic.removesuffix('の件')}：{title}"
    return f"E|{title}|{when}|{dur}"


def examples_from_labeled(lines, answers, none_keep_rate=0.3):
    """正解の文字列が付いた会話（Gemini に作らせたもの・人が直したもの）から (見せる文字列, 正解) を作る。"""
    examples = []
    for i, answer in enumerate(answers):
        if answer == "なし" and random.random() > none_keep_rate:
            continue
        examples.append(("\n".join(window(lines, i)), answer))
    return examples


def make_examples(n_dialogues, none_keep_rate=0.3):
    """(見せる文字列, 正解の文字列) の組を作る。「なし」は多すぎるので一部だけ残す。"""
    examples = []
    for _ in range(n_dialogues):
        lines, answers = make_dialogue()
        for i, answer in enumerate(answers):
            if answer is None and random.random() > none_keep_rate:
                continue
            seen = "\n".join(window(lines, i))
            examples.append((seen, format_answer(answer, seen)))
    return examples
