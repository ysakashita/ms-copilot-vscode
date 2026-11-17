import * as vscode from "vscode";
import { ChatViewProvider } from "./chatView";

export function activate(context: vscode.ExtensionContext): void {
  const chatViewProvider = new ChatViewProvider();
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider("copilotBridge.chatView", chatViewProvider),
    vscode.commands.registerCommand("copilotBridge.openChat", () => {
      vscode.commands.executeCommand("copilotBridge.chatView.focus");
    }),
    vscode.commands.registerCommand("copilotBridge.startContainer", () => {
      vscode.window.showInformationMessage("TODO: commands.ts で実装");
    }),
    vscode.commands.registerCommand("copilotBridge.stopContainer", () => {
      vscode.window.showInformationMessage("TODO: commands.ts で実装");
    }),
    vscode.commands.registerCommand("copilotBridge.showLogs", () => {
      vscode.window.showInformationMessage("TODO: commands.ts で実装");
    })
  );
}

export function deactivate(): void {}
