// サイドバーのWebviewと会話履歴の管理

import * as vscode from "vscode";
import { BridgeClient, ChatMessage } from "./api";

type WebviewToHostMessage =
  | { type: "send"; text: string }
  | { type: "stop" }
  | { type: "newChat" };

export class ChatViewProvider implements vscode.WebviewViewProvider {
  private view: vscode.WebviewView | undefined;
  private history: ChatMessage[] = [];
  private controller: AbortController | undefined;

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly client: () => BridgeClient
  ) {}

  resolveWebviewView(webviewView: vscode.WebviewView): void {
    this.view = webviewView;
    webviewView.webview.options = {
      enableScripts: true,
      localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, "dist")],
    };
    webviewView.webview.html = this.renderHtml(webviewView.webview);

    webviewView.webview.onDidReceiveMessage((message: WebviewToHostMessage) => {
      switch (message.type) {
        case "send":
          void this.handleSend(message.text);
          break;
        case "stop":
          this.controller?.abort();
          break;
        case "newChat":
          this.handleNewChat();
          break;
      }
    });
  }

  private systemPrompt(): string {
    return vscode.workspace
      .getConfiguration("copilotBridge")
      .get<string>("systemPrompt", "日本語で答えてください。コードは言語名付きのコードブロックで書いてください。");
  }

  private modelName(): string {
    return vscode.workspace.getConfiguration("copilotBridge").get<string>("model", "copilot");
  }

  private async handleSend(text: string): Promise<void> {
    if (!this.view) {
      return;
    }
    if (this.history.length === 0) {
      this.history.push({ role: "system", content: this.systemPrompt() });
    }
    this.history.push({ role: "user", content: text });

    this.controller = new AbortController();
    this.view.webview.postMessage({ type: "assistantStart" });

    let fullText = "";
    try {
      for await (const chunk of this.client().chat(this.modelName(), this.history, this.controller.signal)) {
        fullText += chunk;
        this.view.webview.postMessage({ type: "assistantDelta", text: chunk });
      }
      this.history.push({ role: "assistant", content: fullText });
      this.view.webview.postMessage({ type: "assistantDone" });
    } catch (err) {
      if (fullText) {
        // 停止ボタンによる中断などで、ここまでの内容は履歴に残す
        this.history.push({ role: "assistant", content: fullText });
      }
      const message = err instanceof Error ? err.message : String(err);
      this.view.webview.postMessage({ type: "error", message });
    } finally {
      this.controller = undefined;
    }
  }

  private handleNewChat(): void {
    this.history = [];
    void this.client().resetConversation();
  }

  private renderHtml(webview: vscode.Webview): string {
    const vendorUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, "dist", "webview", "markdown-it.min.js")
    );
    const scriptUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, "dist", "webview", "main.js")
    );
    const nonce = String(Math.random()).slice(2);
    return `<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8" />
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';" />
<style>
  html, body { height: 100%; margin: 0; }
  body {
    display: flex;
    flex-direction: column;
    height: 100%;
    font-family: var(--vscode-font-family);
    color: var(--vscode-foreground);
    background: var(--vscode-editor-background);
  }
  #root { display: flex; flex-direction: column; height: 100%; }
  #log { flex: 1; overflow-y: auto; padding: 8px; }
  .message { margin-bottom: 12px; padding: 6px 8px; border-radius: 4px; }
  .message.user { background: var(--vscode-editorWidget-background); }
  .message.assistant { background: var(--vscode-editor-inactiveSelectionBackground); }
  .message pre {
    background: var(--vscode-textCodeBlock-background);
    padding: 8px;
    overflow-x: auto;
    border-radius: 4px;
  }
  .message code { font-family: var(--vscode-editor-font-family); }
  #composer { border-top: 1px solid var(--vscode-widget-border); padding: 8px; }
  #input {
    width: 100%;
    box-sizing: border-box;
    resize: vertical;
    min-height: 3em;
    background: var(--vscode-input-background);
    color: var(--vscode-input-foreground);
    border: 1px solid var(--vscode-input-border);
    font-family: var(--vscode-font-family);
  }
  #buttons { display: flex; gap: 6px; margin-top: 6px; justify-content: flex-end; }
  button {
    background: var(--vscode-button-background);
    color: var(--vscode-button-foreground);
    border: none;
    padding: 4px 10px;
    cursor: pointer;
  }
  button:hover { background: var(--vscode-button-hoverBackground); }
  button:disabled { opacity: 0.5; cursor: default; }
</style>
</head>
<body>
<div id="root"></div>
<script nonce="${nonce}" src="${vendorUri}"></script>
<script nonce="${nonce}" src="${scriptUri}"></script>
</body>
</html>`;
  }
}
