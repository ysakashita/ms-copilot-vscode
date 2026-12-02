// /api/chat の NDJSON ストリームを読むクライアント、/healthz、/bridge/reset

export interface ChatMessage {
  role: "system" | "user" | "assistant";
  content: string;
}

export interface HealthStatus {
  status: "READY" | "BUSY" | "LOGIN_REQUIRED" | "ERROR";
  last_success_at: string | null;
  queue_length: number;
}

export class BridgeClient {
  constructor(private readonly apiBase: string) {}

  async healthz(): Promise<HealthStatus> {
    const resp = await fetch(`${this.apiBase}/healthz`);
    if (!resp.ok) {
      throw new Error(`healthz failed: ${resp.status}`);
    }
    return (await resp.json()) as HealthStatus;
  }

  async resetConversation(): Promise<void> {
    const resp = await fetch(`${this.apiBase}/bridge/reset`, { method: "POST" });
    if (!resp.ok) {
      throw new Error(`reset failed: ${resp.status}`);
    }
  }

  /**
   * 編集・エラー修正用。毎回新しい会話で送られ、チャットの履歴には影響しない
   * (サーバー側の /api/generate は ConversationManager に触れない設計)。
   */
  async generate(model: string, prompt: string): Promise<string> {
    const resp = await fetch(`${this.apiBase}/api/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model, prompt, stream: false }),
    });
    const text = await resp.text();
    if (!resp.ok) {
      let detail = text;
      try {
        detail = JSON.parse(text).detail ?? text;
      } catch {
        // レスポンスがJSONでない場合はそのまま使う
      }
      throw new Error(detail);
    }
    const line = text.trim().split("\n")[0] ?? "";
    const parsed = JSON.parse(line);
    return parsed.response as string;
  }

  /**
   * ワンショットの質問・調査用。/api/chat を stream:false で呼び、
   * 会話全体の回答をまとめて返す。サイドバーのチャット履歴とは無関係の
   * 単発メッセージ配列を渡す(継続判定は壊れない設計 — ConversationManager
   * は前回の digest と一致しなければ安全に新規会話として扱うため)。
   */
  async chatOnce(model: string, messages: ChatMessage[]): Promise<string> {
    const resp = await fetch(`${this.apiBase}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model, messages, stream: false }),
    });
    const text = await resp.text();
    if (!resp.ok) {
      let detail = text;
      try {
        detail = JSON.parse(text).detail ?? text;
      } catch {
        // レスポンスがJSONでない場合はそのまま使う
      }
      throw new Error(detail);
    }
    const parsed = JSON.parse(text);
    return parsed.message.content as string;
  }

  /** 増えた分のテキストを順に返す。サーバーがエラー行を送ってきたら例外を投げる。 */
  async *chat(model: string, messages: ChatMessage[], signal?: AbortSignal): AsyncGenerator<string> {
    const resp = await fetch(`${this.apiBase}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model, messages, stream: true }),
      signal,
    });
    if (!resp.ok || !resp.body) {
      throw new Error(`chat failed: ${resp.status}`);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });

        let newlineIndex: number;
        while ((newlineIndex = buffer.indexOf("\n")) !== -1) {
          const line = buffer.slice(0, newlineIndex);
          buffer = buffer.slice(newlineIndex + 1);
          if (!line.trim()) {
            continue;
          }
          const parsed = JSON.parse(line);
          if (parsed.error) {
            throw new Error(parsed.error);
          }
          const content: string | undefined = parsed.message?.content;
          if (content) {
            yield content;
          }
          if (parsed.done) {
            return;
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  }
}
