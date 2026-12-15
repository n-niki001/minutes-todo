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
    # 引き受けるときの返事の言い方（「出します」だけでなく「いけます」「対応します」なども覚えさせる）
    accept = random.choice([masu, masu, "いけます", "対応します", "やっておきます", "出せます"])
    pattern = random.randrange(12)
    if pattern in (8, 9):
        # 「までにで大丈夫」とならないよう、後ろに「で」が付く言い方では「に」「には」を外す
        due = due.removesuffix("には").removesuffix("に")
    # speakers は各行を誰が言ったか（None は司会など担当者以外）。話者名つきの形式で使う
    if pattern == 0:  # 1行で依頼と期限
        lines, speakers = [f"{name}さん、{lead}{obj}、{due}{te}もらえますか。"], [None]
    elif pattern == 1:  # 依頼 → 期限つきで返事
        lines, speakers = [f"{name}さん、{lead}{obj}を{te}もらえます？", f"はい、{due}{accept}。"], [None, name]
    elif pattern == 2:  # 依頼 → 返事 → 期限を聞く → 期限
        lines = [f"{lead}{obj}なんですけど、{name}さん、お願いできます？", "はい、やります。",
                 random.choice(["いつまでにいけそうですか？", "いつ頃になりそうです？", "期限はどうしましょう？"]),
                 f"{due}{accept}。"]
        speakers = [None, name, None, name]
    elif pattern == 3:  # 名乗らずに引き受ける（話者名が無ければ担当者は分からない）
        lines = [f"{lead}{obj}って誰が{masu[:-2]}ます？", f"あ、私がやっときます。{due}。"]
        speakers, name = [None, name], None
    elif pattern == 4:  # 全員へのお願い
        lines, speakers = [f"あとみんな、{lead}{obj}を{te}ください。{due}。"], [None]
        name = "全員"
    elif pattern == 5:  # 担当者が自分から言う
        lines, speakers = [f"{lead}{obj}は{name}さんの担当でしたよね。", f"はい、{due}{accept}。"], [None, name]
    elif pattern == 6:  # 「◯◯のほうは？」と短く聞かれて、期限で答える
        lines = [f"{name}さん、{lead}{obj}のほうは？", f"{due}{random.choice(['いけます', accept, 'できます'])}。"]
        speakers = [None, name]
    elif pattern == 7:  # 依頼に期限が入っていて、返事は短い
        reply = random.choice([f"はい、{masu}。", "大丈夫です。", "わかりました。", "了解です。", "はい、やります。"])
        lines, speakers = [f"{name}さん、{lead}{obj}、{due}{te}もらえます？", reply], [None, name]
    elif pattern == 8:  # 「◯◯さんにお願いしていいですか」型
        lines = [f"{lead}{obj}、{name}さんにお願いしていいですか。{due}で。", random.choice(["はい。", "承知しました。"])]
        speakers = [None, name]
    elif pattern == 9:  # 期限を確認されて了承する
        lines = [f"{name}さん、{lead}{obj}は{due}で大丈夫ですか？", random.choice(["大丈夫です、やります。", "はい、間に合います。"])]
        speakers = [None, name]
    elif pattern == 10:  # 誰かお願いできる？ → 名乗らずに手を挙げる（話者名つきなら担当者が分かる）
        lines = [f"{lead}{obj}、誰かお願いできます？", f"はい、私が{due}{accept}。"]
        speakers, name = [None, name], None
    else:  # 期限なし
        due = random.choice(["なるべく早めに", "できるだけ早く", "時間のあるときに"])
        lines, speakers = [f"{name}さん、{lead}{obj}、{due}{te}おいてもらえますか。", "わかりました。"], [None, name]
        return lines, [None, ("T", name, title, due)], speakers
    # name が None のものは、話者名つきの形式なら最後に話した人、そうでなければ空にする（make_dialogue で決める）
    return lines, [None] * (len(lines) - 1) + [("T", name, title, due)], speakers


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


def _distractor_segment():
    """ToDo や予定に見えて、実は違う話（過去のお礼、進み具合の確認、個人の予定など）。正解はすべて「なし」。"""
    _, obj, te, _ = _task()
    name, w, h = random.choice(NAMES), random.choice(WEEKDAYS), random.randint(17, 21)
    event = random.choice(EVENTS)
    lines = random.choice([
        [f"先週お願いした{obj}、{name}さんありがとうございました。", "いえいえ。"],
        [f"{obj}ってどうなってます？", random.choice(["もう終わってます。", "先週出しました。", "それは済んでます。"])],
        [f"昨日は{h}時に帰れました。", "珍しいですね笑"],
        [f"あ、私、来週の{w}曜は午前だけ抜けます。", "了解です。"],
        [f"{obj}って、前回{name}さんが{te}くれたやつですよね。", "そうです。"],
        [f"{event}って、もう終わりましたっけ？", f"はい、先週の{w}曜日にやりました。"],
        [f"{obj}は、もう{name}さんに{te}もらいました。", "ありがとうございます。"],
        [f"{event}、いつかやりたいですね。", "日程はまた考えましょう。"],
    ])
    return lines, [None] * len(lines), [None] * len(lines)


GIVEN_NAMES = ["健太", "美咲", "誠", "由美", "翔", "拓也", "恵", "大輔", "彩", "亮", "光", "優", "直樹", "千尋"]
# 話者名つき（「[00:01:23] 佐藤 健太: 発言」）の形式にする会議の割合
SPEAKER_STYLE_RATE = 0.3


def make_dialogue(n_segments=None):
    """1回分の会議の文字起こし（行のリスト）と、各行の正解（None か項目のタプル）を作る。"""
    lines, answers, speakers = [], [], []
    for _ in range(n_segments or random.randint(4, 10)):
        r = random.random()
        if r < 0.2:
            seg_lines = [random.choice(CHATTER) for _ in range(random.randint(1, 3))]
            seg_answers, seg_speakers = [None] * len(seg_lines), [None] * len(seg_lines)
        elif r < 0.32:
            seg_lines, seg_answers, seg_speakers = _distractor_segment()
        else:
            topic = random.choice(TOPICS) if random.random() < 0.6 else None
            if topic and random.random() < 0.5:
                # 「次、会議Bの件。」のように話題を切り替える行を先に入れる
                lines.append(random.choice([f"次、{topic}。", f"じゃあ{topic}から。", f"続いて{topic}について。"]))
                answers.append(None)
                speakers.append(None)
            if r < 0.72:
                seg_lines, seg_answers, seg_speakers = _task_segment(topic)
            else:
                seg_lines, seg_answers = _event_segment(topic)
                seg_speakers = [None] * len(seg_lines)
        lines += seg_lines
        answers += seg_answers
        speakers += seg_speakers
    if random.random() < SPEAKER_STYLE_RATE:
        return _with_speaker_names(lines, answers, speakers)
    # 話者名が無い形式では、名乗らずに引き受けた人の担当者は分からない
    answers = [("T", "", *a[2:]) if a and a[0] == "T" and a[1] is None else a for a in answers]
    return lines, answers


def _with_speaker_names(lines, answers, speakers):
    """各行の頭に「[時刻] 名字 名前:」を付ける。名乗らずに引き受けた人も、話者名から担当者が分かる。"""
    full = {n: f"{n} {random.choice(GIVEN_NAMES)}" for n in NAMES}
    chair = random.choice(NAMES)
    seconds, out_lines, out_answers = random.randint(0, 30), [], []
    for line, answer, speaker in zip(lines, answers, speakers):
        who = speaker or chair
        seconds += random.randint(3, 15)
        out_lines.append(f"[{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}] {full[who]}: {line}")
        if answer and answer[0] == "T" and answer[1] is None:
            answer = ("T", who, *answer[2:])
        out_answers.append(answer)
    return out_lines, out_answers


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
