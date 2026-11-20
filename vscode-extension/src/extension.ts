import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { ChatViewProvider } from "./chatView";
import { startServer, stopServer, showLogs } from "./commands";
import { registerEditCommand } from "./edit";
import { StatusBarManager } from "./status";

function getConfig() {
  return vscode.workspace.getConfiguration("copilotBridge");
}

function makeClient(): BridgeClient {
  return new BridgeClient(getConfig().get<string>("apiBase", "http://localhost:11434"));
}

export function activate(context: vscode.ExtensionContext): void {
  const chatViewProvider = new ChatViewProvider(context.extensionUri, makeClient);
  const statusBar = new StatusBarManager(
    makeClient,
    () => getConfig().get<number>("pollIntervalSec", 5)
  );

  context.subscriptions.push(
    statusBar,
    vscode.window.registerWebviewViewProvider("copilotBridge.chatView", chatViewProvider),
    vscode.commands.registerCommand("copilotBridge.openChat", () => {
      vscode.commands.executeCommand("copilotBridge.chatView.focus");
    }),
    vscode.commands.registerCommand("copilotBridge.startServer", startServer),
    vscode.commands.registerCommand("copilotBridge.stopServer", stopServer),
    vscode.commands.registerCommand("copilotBridge.showLogs", showLogs),
    vscode.commands.registerCommand("copilotBridge.statusMenu", () => statusBar.showMenu())
  );

  registerEditCommand(context, makeClient, () => getConfig().get<string>("model", "copilot"));
}

export function deactivate(): void {}
