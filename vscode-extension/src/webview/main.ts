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
  logEl.appendChild(el);
  logEl.scrollTop = logEl.scrollHeight;
  return el;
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
