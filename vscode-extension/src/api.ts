// TODO: /api/chat の NDJSON ストリームを読むクライアント、/healthz、/bridge/reset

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
    throw new Error("TODO: not implemented");
  }

  async resetConversation(): Promise<void> {
    throw new Error("TODO: not implemented");
  }

  async *chat(_messages: ChatMessage[], _signal?: AbortSignal): AsyncGenerator<string> {
    throw new Error("TODO: not implemented");
  }
}
