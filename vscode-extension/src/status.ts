// ステータスバーと通知(/healthz のポーリング、LOGIN_REQUIREDの警告)

import * as vscode from "vscode";
import { BridgeClient, HealthStatus } from "./api";
import { startServer, stopServer, showLogs } from "./commands";

type DisplayState = HealthStatus["status"] | "UNREACHABLE";

const LABELS: Record<DisplayState, string> = {
  READY: "$(check) Copilot: READY",
  BUSY: "$(sync~spin) Copilot: 応答中",
  LOGIN_REQUIRED: "$(warning) Copilot: ログインが必要",
  ERROR: "$(error) Copilot: エラー",
  UNREACHABLE: "$(circle-slash) Copilot: 停止中",
};

export class StatusBarManager implements vscode.Disposable {
  private readonly item: vscode.StatusBarItem;
  private timer: ReturnType<typeof setInterval> | undefined;
  private lastState: DisplayState | undefined;

  constructor(private readonly client: () => BridgeClient, private readonly pollIntervalSec: () => number) {
    this.item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 100);
    this.item.command = "copilotBridge.statusMenu";
    this.item.text = LABELS.UNREACHABLE;
    this.item.show();
    this.poll();
    this.schedule();
  }

  private schedule(): void {
    if (this.timer) {
      clearInterval(this.timer);
    }
    this.timer = setInterval(() => this.poll(), this.pollIntervalSec() * 1000);
  }

  private async poll(): Promise<void> {
    let state: DisplayState;
    try {
      const health = await this.client().healthz();
      state = health.status;
    } catch {
      state = "UNREACHABLE";
    }

    this.item.text = LABELS[state];
    if (state === "LOGIN_REQUIRED" && this.lastState !== "LOGIN_REQUIRED") {
      vscode.window.showWarningMessage(
        "Copilot Bridge: ログインが必要です。サーバー起動時に開いたブラウザでログインしてください。"
      );
    }
    this.lastState = state;
  }

  async showMenu(): Promise<void> {
    const pick = await vscode.window.showQuickPick(
      [
        { label: "Open Chat", action: "openChat" },
        { label: "Start Server", action: "startServer" },
        { label: "Stop Server", action: "stopServer" },
        { label: "Show Logs", action: "showLogs" },
      ],
      { placeHolder: "Copilot Bridge" }
    );
    switch (pick?.action) {
      case "openChat":
        await vscode.commands.executeCommand("copilotBridge.openChat");
        break;
      case "startServer":
        startServer();
        break;
      case "stopServer":
        stopServer();
        break;
      case "showLogs":
        showLogs();
        break;
    }
  }

  dispose(): void {
    if (this.timer) {
      clearInterval(this.timer);
    }
    this.item.dispose();
  }
}
