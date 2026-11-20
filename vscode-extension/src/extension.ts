import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { ChatViewProvider } from "./chatView";
import { startServer, stopServer, showLogs } from "./commands";
import { createEditContentProvider, registerEditCommand, registerFixCommand } from "./edit";
import { StatusBarManager } from "./status";

function getConfig() {
  return vscode.workspace.getConfiguration("copilotBridge");
}

function makeClient(): BridgeClient {
  return new BridgeClient(getConfig().get<string>("apiBase", "http://localhost:11434"));
}

export function activate(context: vscode.ExtensionContext): void {
  const editProvider = createEditContentProvider(context);
  const chatViewProvider = new ChatViewProvider(context.extensionUri, makeClient, editProvider);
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

  registerEditCommand(context, editProvider, makeClient, () => getConfig().get<string>("model", "copilot"));
  registerFixCommand(
    context,
    editProvider,
    makeClient,
    () => getConfig().get<string>("model", "copilot"),
    () => getConfig().get<number>("fixContextLines", 30)
  );
}

export function deactivate(): void {}
