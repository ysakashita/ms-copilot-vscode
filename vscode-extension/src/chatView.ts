// TODO: サイドバーのWebviewと会話履歴の管理
import * as vscode from "vscode";

export class ChatViewProvider implements vscode.WebviewViewProvider {
  resolveWebviewView(webviewView: vscode.WebviewView): void {
    webviewView.webview.options = { enableScripts: true };
    webviewView.webview.html = "<p>TODO: chatView.ts で実装</p>";
  }
}
