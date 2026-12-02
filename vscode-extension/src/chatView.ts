// サイドバーのWebviewと会話履歴の管理

import * as vscode from "vscode";
import { BridgeClient, ChatMessage } from "./api";
import { EditContentProvider, showDiffAndApply } from "./edit";
import { PendingActionHost } from "./pendingActionHost";

type CodeBlockAction = "copy" | "insert" | "replace" | "newFile";

type WebviewToHostMessage =
  | { type: "send"; text: string }
  | { type: "stop" }
  | { type: "newChat" }
  | { type: "cancelPendingAction" }
  | { type: "codeBlockAction"; action: CodeBlockAction; code: string; language: string };

interface PendingAction {
  label: string;
  run: (instruction: string) => Promise<void>;
}

export class ChatViewProvider implements vscode.WebviewViewProvider, PendingActionHost {
  private view: vscode.WebviewView | undefined;
  private history: ChatMessage[] = [];
  private controller: AbortController | undefined;
  private pendingAction: PendingAction | null = null;

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly client: () => BridgeClient,
    private readonly editProvider: EditContentProvider
  ) {}

  /** チャットの入力欄を、次の送信だけ編集系コマンドの指示入力として使う。 */
  beginPendingAction(label: string, run: (instruction: string) => Promise<void>): void {
    this.pendingAction = { label, run };
    void (async () => {
      await vscode.commands.executeCommand("msCopilotBridge.chatView.focus");
      this.view?.webview.postMessage({ type: "pendingAction", label });
    })();
  }

  private cancelPendingAction(): void {
    this.pendingAction = null;
    this.view?.webview.postMessage({ type: "pendingAction", label: null });
  }

  private async runPendingAction(instruction: string): Promise<void> {
    const action = this.pendingAction;
    this.pendingAction = null;
    this.view?.webview.postMessage({ type: "pendingAction", label: null });
    if (!action) {
      return;
    }
    this.view?.webview.postMessage({ type: "setBusy", busy: true });
    try {
      await action.run(instruction);
    } catch (err) {
      // ここで拾わないとunhandled rejectionになり、何も表示されず静かに
      // 失敗したように見える(「待っているのかエラーなのか分からない」の原因)。
      const message = err instanceof Error ? err.message : String(err);
      vscode.window.showErrorMessage(`MS Copilot Bridge: ${message}`);
    } finally {
      this.view?.webview.postMessage({ type: "setBusy", busy: false });
    }
  }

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
          if (this.pendingAction) {
            void this.runPendingAction(message.text);
          } else {
            void this.handleSend(message.text);
          }
          break;
        case "stop":
          this.controller?.abort();
          break;
        case "newChat":
          this.handleNewChat();
          break;
        case "cancelPendingAction":
          this.cancelPendingAction();
          break;
        case "codeBlockAction":
          void this.handleCodeBlockAction(message.action, message.code, message.language);
          break;
      }
    });
  }

  private async handleCodeBlockAction(action: CodeBlockAction, code: string, language: string): Promise<void> {
    switch (action) {
      case "copy":
        await vscode.env.clipboard.writeText(code);
        break;
      case "insert": {
        const editor = vscode.window.activeTextEditor;
        if (!editor) {
          vscode.window.showWarningMessage("MS Copilot Bridge: No active editor to insert into.");
          return;
        }
        await editor.edit((editBuilder) => {
          editBuilder.insert(editor.selection.active, code);
        });
        break;
      }
      case "replace": {
        const editor = vscode.window.activeTextEditor;
        if (!editor || editor.selection.isEmpty) {
          vscode.window.showWarningMessage("MS Copilot Bridge: Select some code to replace first.");
          return;
        }
        const fileName = vscode.workspace.asRelativePath(editor.document.uri);
        await showDiffAndApply(
          this.editProvider,
          editor.document,
          editor.selection,
          code,
          `MS Copilot Edit: ${fileName}`
        );
        break;
      }
      case "newFile": {
        const doc = await vscode.workspace.openTextDocument({ content: code, language: language || undefined });
        await vscode.window.showTextDocument(doc);
        break;
      }
    }
  }

  private systemPrompt(): string {
    return vscode.workspace
      .getConfiguration("msCopilotBridge")
      .get<string>("systemPrompt", "日本語で答えてください。コードは言語名付きのコードブロックで書いてください。");
  }

  private modelName(): string {
    return vscode.workspace.getConfiguration("msCopilotBridge").get<string>("model", "mscopilot");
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
  .code-block-wrapper { position: relative; margin: 8px 0; }
  .code-toolbar {
    display: flex;
    gap: 4px;
    justify-content: flex-end;
    margin-bottom: 2px;
  }
  .code-toolbar .code-action {
    background: var(--vscode-button-secondaryBackground, var(--vscode-button-background));
    color: var(--vscode-button-secondaryForeground, var(--vscode-button-foreground));
    border: none;
    padding: 2px 8px;
    font-size: 0.85em;
    cursor: pointer;
  }
  .code-toolbar .code-action:hover {
    background: var(--vscode-button-secondaryHoverBackground, var(--vscode-button-hoverBackground));
  }
  .code-block-wrapper pre { margin: 0; }
  #composer { border-top: 1px solid var(--vscode-widget-border); padding: 8px; }
  #pendingBanner {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    margin-bottom: 6px;
    padding: 4px 8px;
    border-radius: 4px;
    background: var(--vscode-editorWidget-background);
    border: 1px solid var(--vscode-widget-border);
    font-size: 0.9em;
  }
  /* #pendingBanner { display: flex } はID指定のため、hidden属性の
     既定スタイル([hidden] { display: none }、属性指定で優先度が低い)より
     優先されてしまい、hidden=true にしても消えなかった。明示的に上書きする。 */
  #pendingBanner[hidden] { display: none; }
  #pendingLabel { overflow-wrap: anywhere; }
  #cancelPendingBtn {
    background: transparent;
    color: var(--vscode-foreground);
    border: 1px solid var(--vscode-widget-border);
    padding: 2px 8px;
    font-size: 0.85em;
    flex-shrink: 0;
  }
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
