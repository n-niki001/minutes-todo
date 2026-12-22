# 議事録 ToDo アシスタント

会議の会話から ToDo と予定を取り出し、カレンダーで管理・共有できる Web アプリケーションです。

Google Meet で会議の文字起こしができるようになり、その後の作業を助けるアプリがあれば、決まった作業の担当者や期限が埋もれずに済むと考えて開発しました。

![カレンダー画面](docs/images/calendar.jpg)

## 使い方の流れ

1. 会議の文字起こしを貼り付ける（`.txt` ファイルの読み込みもできます）
2. AI が ToDo と予定の候補を取り出す
3. 内容を画面で確認し、直してから登録する
4. カレンダーと ToDo 一覧で管理し、必要ならチームに共有する

AI の結果は間違うことがあるため、必ず人が確認してから登録する作りにしています。

![AI 抽出結果の確認画面](docs/images/confirm.jpg)

## 機能

- **AI 抽出:** 議事録から ToDo（担当者・期限）と予定を取り出す。AI は自作 LLM と Gemini API から選べる
- **カレンダー:** 月・週・リスト表示、ドラッグでの日付変更、Ctrl（Mac は ⌘）＋ドラッグでのコピー、過去の予定からの追加
- **ToDo:** 登録・編集・削除・コピー、状態（未着手・進行中・完了）の切り替え、絞り込み
- **入力補完:** タスク名の続きを自作 LLM が提案する
- **アカウントとチーム:** 新規登録、招待コードでのチーム参加。見えるのは自分のものとチームに共有されたものだけで、削除できるのは持ち主だけ

## 使用技術

| 分類 | 技術 |
|---|---|
| 言語・フレームワーク | Python 3.12 / Django 6.1 |
| 画面 | Django テンプレート、CSS、JavaScript、FullCalendar 6.1 |
| データベース | SQLite |
| AI | PyTorch 2.11（自作 LLM）、Gemini API |

### 自作 LLM について

GPT と同じ仕組みの小さなモデルを PyTorch で書き、用途別に2つ学習させています。

| モデル | 役割 | 大きさ |
|---|---|---|
| minutesgpt | 会話から ToDo と予定を取り出す | 約300万パラメータ |
| autocomplete | タスク名の続きを提案する | 約80万パラメータ |

練習用の小さなモデルなので、抽出の精度には限りがあります。日付の計算もできないため、期限と日時は確認画面で入力します。確認画面で直した内容は記録され、次の学習に使えます。

## 動かし方

Windows（PowerShell）と Python 3.12 で確認しています。

```powershell
git clone https://github.com/n-niki001/minutes-todo.git
cd minutes-todo
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

PyTorch は GPU（CUDA 12.8）版を入れるため、ダウンロードに時間がかかります。GPU が無い PC では CPU で動きます。

`.env.example` を `.env` という名前でコピーし、`SECRET_KEY` を次のコマンドで出した文字列に変えます。

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

データベースを作って起動し、<http://localhost:8000> を開きます。最初に「アカウントを作成」から登録してください。

```powershell
python manage.py migrate
python manage.py runserver
```

### AI を使えるようにする

どちらか一方だけでも使えます。

- **Gemini API:** [Google AI Studio](https://aistudio.google.com) で発行したキーを、`.env` の `GEMINI_API_KEY` に設定します。議事録の内容は Google に送信されます。
- **自作 LLM:** 学習済みのモデルはリポジトリに含めていないので、手元で学習します。GPU での実行をおすすめします。

```powershell
python manage.py train_autocomplete
python manage.py train_minutesgpt
```

## テスト

```powershell
python manage.py test planner
```

## 設計

### ER図

![ER図](docs/images/er.png)

### 構成図

![構成図](docs/images/infra.png)

### フォルダ構成

```text
config/            Django の設定
planner/
  models.py        データの定義と、共有範囲の判定
  forms.py         入力チェック
  views/           画面ごとの処理
  ai/              AI の呼び出し（自作 LLM・Gemini）
  gpt/             自作 LLM の共通部分（モデル本体）
  minutesgpt/      抽出用モデルの学習データ作り・抽出・採点
  autocomplete/    入力補完用モデル
  management/      学習・採点のコマンド
  templates/       画面の HTML
  static/          CSS・JavaScript
  tests/           テスト
```

## 今後の課題

- 公開環境向けの設定（今はローカルでの利用が前提）
- 議事録ファイルのサイズと、招待コードの試行回数の制限
- 自作 LLM の抽出精度の向上
