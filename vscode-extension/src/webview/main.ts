// Webview内の描画(markdown-it によるMarkdown表示、入力欄、停止/新しい会話ボタン)
//
// このファイルはモジュールシステムを使わない素のスクリプトとしてコンパイル
// される(tsconfig.webview.json)。markdown-it は同じHTMLで先に読み込む
// vendor/markdown-it.min.js がグローバル変数 `markdownit` を提供する。

declare const markdownit: (options: Record<string, unknown>) => { render(src: string): string };
declare function acquireVsCodeApi(): { postMessage: (message: unknown) => void };

const vscode = acquireVsCodeApi();
const md = markdownit({ html: false, linkify: true, breaks: true });

type HostToWebviewMessage =
  | { type: "userMessage"; text: string }
  | { type: "assistantStart" }
  | { type: "assistantDelta"; text: string }
  | { type: "assistantDone" }
  | { type: "error"; message: string }
  | { type: "clear" }
  | { type: "setBusy"; busy: boolean };

type CodeBlockAction = "copy" | "insert" | "replace" | "newFile";

const root = document.getElementById("root")!;
root.innerHTML = `
  <div id="log"></div>
  <div id="composer">
    <textarea id="input" placeholder="Type a message (Ctrl+Enter to send)"></textarea>
    <div id="buttons">
      <button id="newChatBtn">New Chat</button>
      <button id="sendBtn">Send</button>
      <button id="stopBtn" disabled>Stop</button>
    </div>
  </div>
`;

const logEl = document.getElementById("log")!;
const inputEl = document.getElementById("input") as HTMLTextAreaElement;
const sendBtn = document.getElementById("sendBtn") as HTMLButtonElement;
const stopBtn = document.getElementById("stopBtn") as HTMLButtonElement;
const newChatBtn = document.getElementById("newChatBtn") as HTMLButtonElement;

let currentAssistantEl: HTMLDivElement | null = null;
let currentAssistantText = "";

function appendMessage(role: "user" | "assistant", text: string): HTMLDivElement {
  const el = document.createElement("div");
  el.className = `message ${role}`;
  el.innerHTML = md.render(text);
  if (role === "assistant") {
    enhanceCodeBlocks(el);
  }
  logEl.appendChild(el);
  logEl.scrollTop = logEl.scrollHeight;
  return el;
}

/** MS Copilotの回答中のコードブロックに Copy/Insert/Replace/New File のツールバーを付ける。 */
function enhanceCodeBlocks(container: HTMLElement): void {
  container.querySelectorAll("pre > code").forEach((codeEl) => {
    const pre = codeEl.parentElement as HTMLPreElement;
    const code = codeEl.textContent ?? "";
    const langMatch = /language-(\S+)/.exec(codeEl.className);
    const language = langMatch ? langMatch[1] : "";

    const wrapper = document.createElement("div");
    wrapper.className = "code-block-wrapper";
    pre.replaceWith(wrapper);

    const toolbar = document.createElement("div");
    toolbar.className = "code-toolbar";
    const actions: { action: CodeBlockAction; label: string }[] = [
      { action: "copy", label: "Copy" },
      { action: "insert", label: "Insert" },
      { action: "replace", label: "Replace Selection" },
      { action: "newFile", label: "New File" },
    ];
    for (const { action, label } of actions) {
      const btn = document.createElement("button");
      btn.className = "code-action";
      btn.textContent = label;
      btn.addEventListener("click", () => {
        vscode.postMessage({ type: "codeBlockAction", action, code, language });
      });
      toolbar.appendChild(btn);
    }

    wrapper.appendChild(toolbar);
    wrapper.appendChild(pre);
  });
}

function setBusy(busy: boolean): void {
  sendBtn.disabled = busy;
  stopBtn.disabled = !busy;
}

sendBtn.addEventListener("click", send);
inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    send();
  }
});
stopBtn.addEventListener("click", () => {
  vscode.postMessage({ type: "stop" });
});
newChatBtn.addEventListener("click", () => {
  vscode.postMessage({ type: "newChat" });
  logEl.innerHTML = "";
});

function send(): void {
  const text = inputEl.value.trim();
  if (!text || sendBtn.disabled) {
    return;
  }
  appendMessage("user", text);
  vscode.postMessage({ type: "send", text });
  inputEl.value = "";
}

window.addEventListener("message", (event: MessageEvent<HostToWebviewMessage>) => {
  const message = event.data;
  switch (message.type) {
    case "userMessage":
      appendMessage("user", message.text);
      break;
    case "assistantStart":
      currentAssistantText = "";
      currentAssistantEl = appendMessage("assistant", "");
      setBusy(true);
      break;
    case "assistantDelta":
      currentAssistantText += message.text;
      if (currentAssistantEl) {
        currentAssistantEl.innerHTML = md.render(currentAssistantText);
        enhanceCodeBlocks(currentAssistantEl);
        logEl.scrollTop = logEl.scrollHeight;
      }
      break;
    case "assistantDone":
      currentAssistantEl = null;
      setBusy(false);
      break;
    case "error":
      appendMessage("assistant", `⚠️ ${message.message}`);
      currentAssistantEl = null;
      setBusy(false);
      break;
    case "clear":
      logEl.innerHTML = "";
      break;
    case "setBusy":
      setBusy(message.busy);
      break;
  }
});
