import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { registerAskProjectCommand } from "./askProject";
import { ChatViewProvider } from "./chatView";
import { startServer, stopServer, showLogs } from "./commands";
import { createEditContentProvider, registerEditCommand, registerFixCommand } from "./edit";
import { registerEditMultipleFilesCommand } from "./editMultipleFiles";
import { registerFixFromErrorCommand } from "./fixFromError";
import { StatusBarManager } from "./status";

function getConfig() {
  return vscode.workspace.getConfiguration("msCopilotBridge");
}

function makeClient(): BridgeClient {
  return new BridgeClient(getConfig().get<string>("apiBase", "http://localhost:11434"));
}

export function activate(context: vscode.ExtensionContext): void {
  const editProvider = createEditContentProvider(context);
  const chatViewProvider = new ChatViewProvider(context.extensionUri, makeClient, editProvider);
  const statusBar = new StatusBarManager(
    makeClient,
    () => getConfig().get<number>("pollIntervalSec", 30)
  );

  context.subscriptions.push(
    statusBar,
    vscode.window.registerWebviewViewProvider("msCopilotBridge.chatView", chatViewProvider),
    vscode.commands.registerCommand("msCopilotBridge.openChat", () => {
      vscode.commands.executeCommand("msCopilotBridge.chatView.focus");
    }),
    vscode.commands.registerCommand("msCopilotBridge.startServer", startServer),
    vscode.commands.registerCommand("msCopilotBridge.stopServer", stopServer),
    vscode.commands.registerCommand("msCopilotBridge.showLogs", showLogs),
    vscode.commands.registerCommand("msCopilotBridge.statusMenu", () => statusBar.showMenu())
  );

  registerEditCommand(
    context,
    editProvider,
    makeClient,
    () => getConfig().get<string>("model", "mscopilot"),
    chatViewProvider
  );
  registerFixCommand(
    context,
    editProvider,
    makeClient,
    () => getConfig().get<string>("model", "mscopilot"),
    () => getConfig().get<number>("fixContextLines", 30)
  );
  registerFixFromErrorCommand(
    context,
    editProvider,
    makeClient,
    () => getConfig().get<string>("model", "mscopilot"),
    () => getConfig().get<number>("fixContextLines", 30)
  );
  registerEditMultipleFilesCommand(
    context,
    editProvider,
    makeClient,
    () => getConfig().get<string>("model", "mscopilot"),
    chatViewProvider
  );
  registerAskProjectCommand(
    context,
    editProvider,
    makeClient,
    () => getConfig().get<string>("model", "mscopilot"),
    chatViewProvider
  );
}

export function deactivate(): void {}
