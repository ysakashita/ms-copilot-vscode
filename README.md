# MS Copilot Bridge

MS Copilot Webを Playwright で操作し、**Ollama互換のHTTP API**として公開するブリッジ。VS Code拡張のContinue、または専用VS Code拡張から、ローカルのOllamaと同じ設定でMS Copilotを使えるようにする。

## 構成

- `src/mscopilot_bridge/core/` — Playwright操作・会話管理・Markdown変換など、Ollamaの形式を知らないコア層
- `src/mscopilot_bridge/server/` — FastAPIによるOllama互換API
- `config/selectors.yaml` — 画面要素のセレクタ(MS Copilot Web側の変更があれば調査し直す)
- `scripts/spike_explore.py` — 画面調査用の使い捨てスクリプト
- `tests/` — 単体テスト・サーバーテスト(偽物ドライバーでブラウザなしに実行可能)
- `vscode-extension/` — 専用VS Code拡張

## 必要なもの

- Python 3.11以上([uv](https://docs.astral.sh/uv/)があれば使うが、無くてもpip+venvで動く)
- Microsoftアカウント(MS Copilot Webにログインできるもの)

## ローカルでの動作確認(ブラウザが手元で開く)

```bash
make setup   # Python依存関係 + Playwright Chromiumをインストール
```

### 初回ログイン(必ず先にこちらを実行する)

`cli.py`やサーバーはログイン判定を10秒ほどしか待たずに失敗してブラウザを閉じてしまうため、**初回ログイン(パスワード入力やMFAに時間がかかる場合)に使うと、入力の途中でブラウザが落ちる**。初回ログインは必ず`scripts/spike_explore.py`で行うこと(タイムアウトせず、Enterキーを押すまで待ち続ける)。

```bash
make login
```

`MSCOPILOT_URL`・`PROFILE_DIR`を指定しない場合は既定値(それぞれ`https://m365.cloud.microsoft/chat`・`$HOME/.spike-profile`)が使われる。別のURL・アカウントを使う場合は`MSCOPILOT_URL`と`PROFILE_DIR`(プロファイルが混ざらないよう別名にする)を環境変数で指定する。

ブラウザが開いたらログインを済ませ、ターミナルで「ログインを終えたら Enter」のところでEnterを押す。以降は同じ`PROFILE_DIR`にログイン状態が残るので、ログインが終わったら質問を送らずに空欄Enter→Enterで終了してよい。

### 通常の動作確認

ログイン済みのプロファイルができたら、`cli.py`やサーバーが使える。

```bash
.venv/bin/python -m mscopilot_bridge.cli "質問文"
```

サーバーとして起動する場合:

```bash
make server
```

(別のプロファイルを使う場合のみ`PROFILE_DIR`を指定する。)

`LOG_LEVEL=DEBUG`を付けると、リクエストごとのプロンプト・回答本文もログに出る(個人のコードが残るため通常は付けない)。

`cli.py`は実行のたびにブラウザを新規起動・終了する。認証方式の都合で起動のたびに手動対応が必要になることがあるため、継続して使う場合はサーバーを起動したままにして、`curl`等でリクエストを送る運用にする。

## 専用VS Code拡張

`vscode-extension/` にある、このブリッジ専用のVS Code拡張。Continueを使わなくても、これだけでサーバーの起動からチャット・編集まで一通り行える。

機能:

- サイドバーのチャット(ストリーミング表示、Markdown整形)
- ステータスバーからのサーバー起動・停止・ログ表示
- コードを選択して指示を送る編集モード(差分を表示してApply/Discard)
- チャットの回答中のコードブロックに付くCopy/Insert/Replace Selection/New Fileボタン
- エディタの診断(赤波線)に対する「Fix with MS Copilot」のクイックフィックス(電球メニュー)
- コンソールのエラーメッセージをコピーして実行する「Fix from Error Message」(言語を問わず、エラー文中の「ファイルパス:行番号」からワークスペース内の対象ファイルを自動特定して修正)
- エクスプローラーで複数ファイルを選択して実行する「Edit Multiple Files」(まとめて指示を出し、ファイルごとに差分を順番に表示してApply/Discard)。コマンドパレットから「Edit All Files in Workspace」を実行すれば、`code .`で開いたフォルダ配下の全ファイル(`.gitignore`等で除外される依存ライブラリ等は対象外)を自動で対象にできる(ファイル数が多いときは確認あり)
- ワークスペース全体を自動でコンテキストにして質問・生成を行う「Ask About Project」(例:「このプロジェクトのREADME.mdを作って」「〇〇を出力しているファイルはどれ?」。質問だけなら回答を新しいタブで表示し、ファイルの作成・編集が必要ならファイルごとに新規作成の確認、または差分→Apply)

「Edit Selection」「Edit Multiple Files」「Edit All Files in Workspace」「Ask About Project」はいずれも、コマンドを実行するとチャットパネルが開き、指示待ち状態になる(入力欄の上に対象が表示される)。チャットと同じ入力欄に指示を入力してSendを押すと実行され、Cancelでいつでも取りやめられる。

キーボードショートカット(Windows/Linuxは`Ctrl+Alt+...`):

| コマンド | ショートカット(Mac) |
| --- | --- |
| Edit Selection(選択中のみ) | `Cmd+Alt+E` |
| Edit Multiple Files | `Cmd+Alt+Shift+E` |
| Edit All Files in Workspace | `Cmd+Alt+Shift+A` |
| Ask About Project | `Cmd+Alt+Q` |
| Fix from Error Message | `Cmd+Alt+F` |

(`Cmd+K`始まりのチェインキーは他の拡張機能と衝突しやすいため使っていない。例: kubernetes-snippets拡張が`Cmd+K Cmd+E`に`secrets.base64Encode`を割り当てており、以前はそちらが実行されてしまっていた。)

他の拡張と衝突する場合は、VS Codeの「キーボードショートカット」設定(`Cmd+K Cmd+S`)から`msCopilotBridge`で検索して変更できる。

インストール:

```bash
make extension
```

`npm install` → ビルド(tsc) → `.vsix`パッケージ化 → `code --install-extension`までを一括で行う(`uv`は不要)。インストール後はVS Codeのウィンドウをリロードすれば、左のアクティビティバーに「MS Copilot」アイコンが表示される。コードを変更した場合は同じコマンドで再インストールできる。

主な設定(VS Codeの設定で`msCopilotBridge.*`):

| 設定 | 既定値 | 内容 |
| --- | --- | --- |
| `msCopilotBridge.apiBase` | `http://localhost:11434` | ブリッジのURL |
| `msCopilotBridge.model` | `mscopilot` | `/api/chat`に渡すモデル名 |
| `msCopilotBridge.systemPrompt` | (日本語で答える指示) | 会話の先頭に付けるsystemメッセージ |
| `msCopilotBridge.bridgeDir` | (空欄) | ブリッジ(`pyproject.toml`があるフォルダ)。空欄ならワークスペースのルート |
| `msCopilotBridge.profileDir` | (空欄) | サーバー起動時に`PROFILE_DIR`として渡す値。空欄ならサーバー側の既定値を使う |
| `msCopilotBridge.fixContextLines` | `30` | エラー修正時に診断箇所の前後何行をMS Copilotへの指示に含めるか |

## Continueとの連携

`~/.continue/config.yaml`:

```yaml
name: MS Copilot Bridge
version: 1.0.0
schema: v1
models:
  - name: MS Copilot (Web)
    provider: ollama
    model: mscopilot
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
| `MSCOPILOT_URL` | `https://m365.cloud.microsoft/chat` | 開くURL |
| `PROFILE_DIR` | `$HOME/.spike-profile` | ブラウザプロファイルの保存先 |
| `MODEL_NAME` | `mscopilot` | Ollama APIで見せるモデル名 |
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
make test
```

ブラウザなしで動くユニットテスト・サーバーテストのみ(偽物ドライバーを使用)。

## 対象外(第1版)

エージェントモード(ツール呼び出し)、オートコンプリート、OpenAI互換API、画像入力、複数ユーザー同時利用。

## 注意

ポートは`127.0.0.1`のみに公開し、LANには公開しない。
