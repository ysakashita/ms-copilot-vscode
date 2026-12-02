# API リファレンス

MS Copilot Bridgeが公開する、[Ollama](https://github.com/ollama/ollama)互換のHTTP API。**VS Code拡張やContinueを経由せず、このAPIを直接呼んで自分のプログラムを作りたい人向け**のリファレンス。既存のOllamaクライアント(ライブラリ・ツール)をそのまま向け先だけ変えて使うことも想定している。`127.0.0.1`のみに公開され、認証は無い(LANに公開しないこと)。

ベースURL: `http://localhost:11434`(既定。ポートはサーバー起動時の指定による)

## 本家Ollamaとの違い

- 実装されているのは`/api/chat`・`/api/generate`・`/api/tags`・`/api/show`・`/api/version`のみ。`/api/pull`・`/api/embeddings`などモデル管理・埋め込み系のエンドポイントは無い(呼ぶと404)。
- モデルは常に1つ(`MODEL_NAME`、既定`mscopilot`)だけで、切り替え不可。
- `images`(画像入力)は未対応(400エラー)。`tools`(function calling)は指定しても無視される(真のツール呼び出しは無く、ログに警告が出るだけ)。
- 裏側がブラウザ操作1つなので、リクエストは常に直列処理(同時に1件まで)。他のリクエストの完了を待つ間、`QUEUE_TIMEOUT_S`(既定300秒)を超えると503になる。
- `/api/generate`は`stream: false`を指定しても、レスポンスは常にNDJSON(1行+末尾改行)で返る(後述)。

## エンドポイント一覧

| メソッド | パス | 用途 |
| --- | --- | --- |
| GET | `/` | 疎性確認(Ollamaの文字列を返す) |
| GET | `/api/version` | バージョン情報 |
| GET | `/api/tags` | 利用可能なモデル一覧 |
| POST | `/api/show` | モデル情報の取得 |
| POST | `/api/chat` | チャット(会話履歴あり、継続判定あり) |
| POST | `/api/generate` | 単発生成(会話履歴を汚さない) |
| GET | `/healthz` | ブリッジ自体の状態確認 |
| POST | `/bridge/reset` | 会話をリセットし、次回送信で新しい会話を開始させる |

---

### `POST /api/chat`

サイドバーのチャットなど、**会話を継続する**用途。VS Code拡張の「Ask About Project」もこれを使う(ただし会話履歴の継続判定には影響しない単発呼び出しとして)。

**リクエスト:**

```json
{
  "model": "mscopilot",
  "messages": [
    { "role": "system", "content": "..." },
    { "role": "user", "content": "..." }
  ],
  "stream": true
}
```

- `messages[].role`: `system` | `user` | `assistant`
- `stream`: `true`ならNDJSON(1行1JSON)でチャンクを順次返す。`false`なら完了まで待って1件返す
- `images`・`tools`は第1版では未対応(`images`指定時は400、`tools`指定時は無視して警告ログ)

**レスポンス(`stream: false`、またはstream時の最終行)の主なフィールド:**

```json
{
  "model": "mscopilot",
  "created_at": "2026-12-02T...",
  "message": { "role": "assistant", "content": "..." },
  "done": true,
  "done_reason": "stop",
  "eval_count": 123
}
```

**会話の継続判定(重要):** `messages`全体のハッシュを前回送信分と比較し、一致すれば「増えた分だけ」をMS Copilot側に送る(差分送信)。一致しなければ、履歴全体を1通にまとめて新規に送る(壊れたことにはならないが、コンテキストが一度リセットされる)。MS Copilot側の実際のブラウザ会話を新しく開くかどうかは別判断で、`/bridge/reset`を呼ぶまでは使い回される。

**エラー:**

| 状況 | ステータス | detail |
| --- | --- | --- |
| 指定モデル名が違う | 404 | `model "..." not found` |
| `images`を指定した | 400 | `images is not supported in v1` |
| 履歴を削ってもなお`MAX_INPUT_CHARS`を超える | 400 | `input exceeds MAX_INPUT_CHARS=...`(実際の文字数超過はpromptの長さによる) |
| ログインが切れている | 503 | ログインが必要という旨のメッセージ |
| 他のリクエストの完了待ちが`QUEUE_TIMEOUT_S`を超えた | 503 | キュー待ちタイムアウトの旨 |
| 画面操作(送信など)自体が失敗した | 500 | `operation failed: send`など |

`stream: true`時、エラーはHTTPステータスではなくNDJSONの1行として`{"error": "..."}`の形で返る(Ollamaクライアント側でのstream処理に合わせるため)。

---

### `POST /api/generate`

Continueのインライン編集(Cmd+I)、VS Code拡張の編集系コマンド(Edit Selection / Edit Multiple Files / Fix from Error 等)が使う、**単発の生成**用途。`ConversationManager`(チャットの継続判定)には一切触れないため、チャットの会話を汚さない。

**リクエスト:**

```json
{
  "model": "mscopilot",
  "prompt": "...",
  "stream": false
}
```

- `stream: true`は未対応(400を返す)
- `prompt`が`MAX_INPUT_CHARS`を超えると400

**レスポンス:**

```json
{
  "model": "mscopilot",
  "created_at": "2026-12-02T...",
  "response": "...",
  "done": true,
  "done_reason": "stop",
  "eval_count": 123
}
```

ボディは常にNDJSON形式(1行+末尾改行)で返る。Ollama本来の`/api/generate`は`stream: false`でもこの形式のため、`stream`の値に関わらず改行区切りとして読むOllamaクライアント(Continue含む)向けの互換措置。

**`EXTRACT_CODE_FOR_EDIT=true`(既定)のときの挙動:** リクエストの`prompt`末尾に「コードブロック1つだけで返して」という指示文(`EDIT_SUFFIX_PROMPT`)を自動で付加する。MS Copilotの回答がコードブロックを含んでいなければ、ファイルを壊さないよう500エラーにする(`response`をそのまま返すと説明文がコードとして適用されてしまうため)。

**エラー:** `/api/chat`とほぼ同様(404/400/503/500)。ただしこちらは会話履歴の継続判定が無いため、`InputTooLongError`は発生しない(prompt自体が`MAX_INPUT_CHARS`を超えるかだけを見る)。

---

### `GET /healthz`

```json
{
  "status": "READY",
  "last_success_at": "2026-12-02T...",
  "queue_length": 0
}
```

- `status`: `READY` | `BUSY` | `LOGIN_REQUIRED` | `ERROR`
- `last_success_at`: 直近で成功したリクエストの時刻(`null`もあり得る)
- `queue_length`: 待機中のリクエスト数(常に直列処理のため、0または1)

---

### `POST /bridge/reset`

```json
{ "ok": true }
```

チャットの会話履歴(継続判定用の状態)をリセットし、次にチャット・編集のどちらを送っても、MS Copilot側に新しい会話を開かせる。VS Code拡張の「New Chat」から呼ばれる。

---

### `GET /api/version` / `GET /api/tags` / `POST /api/show`

Ollamaクライアントの初期化・モデル一覧取得に応答するための互換エンドポイント。`/api/tags`・`/api/show`が返すモデル名は常に`MODEL_NAME`(既定`mscopilot`)の1つだけ。`/api/show`は`model`または`name`どちらのフィールドでも受け付ける(クライアントによって送るフィールド名が違うため)。

---

## 挙動に関わる環境変数

README記載のもの(`MSCOPILOT_URL`・`PROFILE_DIR`・`MODEL_NAME`・`MAX_INPUT_CHARS`・`LOG_LEVEL`)に加え、API呼び出し元の開発で関係しうるもの:

| 変数 | 既定値 | 内容 |
| --- | --- | --- |
| `RESPONSE_TIMEOUT_S` | `180` | MS Copilotの1回の回答を待つ最大秒数。これを超えるとそこまでの内容で打ち切って返す |
| `QUEUE_TIMEOUT_S` | `300` | 他のリクエストの完了待ちの最大秒数。超えると503 |
| `CONTEXT_LENGTH` | `32000` | `/api/show`が返す`model_info."general.context_length"` |
| `EXTRACT_CODE_FOR_EDIT` | `true` | `/api/generate`の「コードブロック1つだけ」強制の有効/無効 |
| `EDIT_SUFFIX_PROMPT` | (コードブロック1つだけで返す指示) | `EXTRACT_CODE_FOR_EDIT=true`時にpromptへ付加する指示文 |

すべて同じ`make server`のコマンドの前に`VAR=値`を付けて指定する(例: `RESPONSE_TIMEOUT_S=600 make server`)。
