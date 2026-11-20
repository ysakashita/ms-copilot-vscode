# Copilot Bridge

Copilot Webを Playwright で操作し、**Ollama互換のHTTP API**として公開するブリッジ。VS Code拡張のContinue、または専用VS Code拡張から、ローカルのOllamaと同じ設定でCopilotを使えるようにする。

詳細な仕様は元の設計書を参照。

## 実装状況

| Step | 内容 | 状態 |
| --- | --- | --- |
| 1 | 画面調査(セレクタ確定) | ✅ |
| 2 | コアライブラリ最小版(CLI動作確認) | ✅ |
| 3 | サーバー最小版(Continueチャット) | ✅ |
| 4 | ストリーミング(NDJSON差分) | ✅ |
| 5 | 差分送信(会話の継続) | ✅ |
| 6 | 編集対応(Continueのインライン編集) | ✅ |
| 7 | コンテナ化 | ✅ |
| 8 | エラー処理の仕上げ | 未着手 |
| 9-10 | 専用VS Code拡張の本実装 | 未着手(雛形のみ) |

## 構成

- `src/copilot_bridge/core/` — Playwright操作・会話管理・Markdown変換など、Ollamaの形式を知らないコア層
- `src/copilot_bridge/server/` — FastAPIによるOllama互換API
- `config/selectors.yaml` — 画面要素のセレクタ(Copilot Web側の変更があれば調査し直す)
- `scripts/spike_explore.py` — 画面調査用の使い捨てスクリプト
- `tests/` — 単体テスト・サーバーテスト(偽物ドライバーでブラウザなしに実行可能)
- `Dockerfile` / `compose.yaml` / `docker/` — コンテナ構成
- `vscode-extension/` — 専用VS Code拡張(現在は雛形のみ)

## 必要なもの

- [uv](https://docs.astral.sh/uv/)(ローカル開発用)
- Docker Desktop(コンテナ運用用)
- 個人のMicrosoftアカウント(Copilot Webにログインできるもの)

## ローカルでの動作確認(ブラウザが手元で開く)

```bash
uv run --extra dev playwright install chromium   # 初回のみ
```

### 初回ログイン(必ず先にこちらを実行する)

`cli.py`やサーバーはログイン判定を10秒ほどしか待たずに失敗してブラウザを閉じてしまうため、**初回ログイン(パスワード入力やMFAに時間がかかる場合)に使うと、入力の途中でブラウザが落ちる**。初回ログインは必ず`scripts/spike_explore.py`で行うこと(タイムアウトせず、Enterキーを押すまで待ち続ける)。

```bash
PROFILE_DIR=.spike-profile uv run python scripts/spike_explore.py
```

`COPILOT_URL`を指定しない場合は既定値(`https://m365.cloud.microsoft/chat`)が使われる。別のURL・アカウントを使う場合は`COPILOT_URL`と`PROFILE_DIR`(プロファイルが混ざらないよう別名にする)を環境変数で指定する。

ブラウザが開いたらログインを済ませ、ターミナルで「ログインを終えたら Enter」のところでEnterを押す。以降は同じ`PROFILE_DIR`にログイン状態が残るので、ログインが終わったら質問を送らずに空欄Enter→Enterで終了してよい。

### 通常の動作確認

ログイン済みのプロファイルができたら、`cli.py`やサーバーが使える。

```bash
PROFILE_DIR=.spike-profile uv run python -m copilot_bridge.cli "質問文"
```

サーバーとして起動する場合:

```bash
PROFILE_DIR=.spike-profile uv run uvicorn copilot_bridge.server.app:app --host 127.0.0.1 --port 11434
```

`LOG_LEVEL=DEBUG`を付けると、リクエストごとのプロンプト・回答本文もログに出る(個人のコードが残るため通常は付けない)。

`cli.py`は実行のたびにブラウザを新規起動・終了する。アカウントによっては認証方式(証明書選択など)の都合で起動のたびに手動対応が必要になることがあるため、継続して使う場合はサーバーを起動したままにして、`curl`等でリクエストを送る運用にする。

## コンテナでの運用

```bash
docker compose up -d --build
```

Ollamaと同じポート(`11434`)を使うため、本物のOllamaを同時には動かせない(どちらかを止めるか、ポートを変更する)。

### 初回ログイン

noVNCではなく**Chrome DevTools Protocol**を使う(非ヘッドレスのままVNCを使わない方針)。

1. 手元のChromeで `chrome://inspect/#devices` を開く
2. 「Discover network targets」の設定で `localhost:9222` を追加
3. 一覧に出てきたページの「inspect」をクリック
4. 開いたDevToolsウィンドウの**左上にあるスマホのアイコン(Toggle screencast)をクリック**(これを押さないとページの実画面が出ず、クリック・入力ができない)
5. 表示されたCopilotの画面でMicrosoftアカウントにログイン
6. `curl http://localhost:11434/healthz` の `status` が `READY` になれば完了

以降はボリュームにログイン状態が残るので、コンテナを作り直してもログインし直す必要はない。

**クライアント証明書によるログイン(スマートカード等)が必要なアカウントではコンテナ化は使えない。** 証明書選択はOSネイティブのダイアログで、CDPの画面共有(ページの中身だけを映す)には映らない上、証明書自体が端末に紐づいていてコンテナには存在しないため、VNCに変えても解決しない。この場合は`## ローカルでの動作確認`の手順(ブラウザが手元のPCで直接開く)でサーバーを運用すること。

## Continueとの連携

`~/.continue/config.yaml`:

```yaml
name: Copilot Bridge
version: 1.0.0
schema: v1
models:
  - name: Copilot (Web)
    provider: ollama
    model: copilot
    apiBase: http://localhost:11434
    roles:
      - chat
      - edit
      - apply
```

チャットはサイドバー、インライン編集はコードを選択して `Cmd+I`(VS Codeのデフォルト)。

## 環境変数

| 変数 | 既定値 | 内容 |
| --- | --- | --- |
| `COPILOT_URL` | `https://m365.cloud.microsoft/chat` | 開くURL |
| `PROFILE_DIR` | `/data/profile` | ブラウザプロファイルの保存先 |
| `CDP_PORT` | `9222` | 初回ログイン用のChrome DevTools Protocolポート |
| `MODEL_NAME` | `copilot` | Ollama APIで見せるモデル名 |
| `CONTEXT_LENGTH` | `32000` | `/api/show`で返すコンテキスト長 |
| `MAX_INPUT_CHARS` | `10000` | 1回の送信で許す最大文字数 |
| `POLL_INTERVAL_MS` | `300` | 回答欄を読む間隔 |
| `STABLE_MS` | `1500` | この間変化がなければ完了とみなす |
| `RESPONSE_TIMEOUT_S` | `180` | 1回答の最大待ち時間 |
| `QUEUE_TIMEOUT_S` | `300` | 前のリクエストの完了を待つ最大時間 |
| `MIN_INTERVAL_S` | `3` | 送信と送信の最小間隔 |
| `EXTRACT_CODE_FOR_EDIT` | `true` | 編集リクエストの回答からコードブロックだけを取り出す |
| `EDIT_SUFFIX_PROMPT` | (日本語の固定文) | 編集リクエストの末尾に付ける指示 |
| `LOG_LEVEL` | `INFO` | `DEBUG`で送受信したプロンプトと回答をログに出す |

## テスト

```bash
uv run --extra dev pytest -q
```

ブラウザなしで動くユニットテスト・サーバーテストのみ(偽物ドライバーを使用)。

## 対象外(第1版)

エージェントモード(ツール呼び出し)、オートコンプリート、OpenAI互換API、画像入力、複数ユーザー同時利用。

## 注意

ポートは`127.0.0.1`のみに公開し、LANには公開しない。
