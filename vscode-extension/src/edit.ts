// 編集(コード選択→指示→差分表示→適用)

import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { extractEditedCode } from "./codeExtract";

const SCHEME = "copilot-bridge-edit";

class EditContentProvider implements vscode.TextDocumentContentProvider {
  private readonly contents = new Map<string, string>();
  private readonly emitter = new vscode.EventEmitter<vscode.Uri>();
  readonly onDidChange = this.emitter.event;

  set(uri: vscode.Uri, content: string): void {
    this.contents.set(uri.toString(), content);
    this.emitter.fire(uri);
  }

  provideTextDocumentContent(uri: vscode.Uri): string {
    return this.contents.get(uri.toString()) ?? "";
  }
}

function buildPrompt(params: {
  language: string;
  fileName: string;
  startLine: number;
  endLine: number;
  instruction: string;
  code: string;
}): string {
  const { language, fileName, startLine, endLine, instruction, code } = params;
  return `Rewrite the following ${language} code (${fileName}, lines ${startLine}-${endLine}) according to the instructions below.
Return the entire rewritten range as a single code block only, with no explanation.

[Instruction]
${instruction}

[Code]
\`\`\`${language}
${code}
\`\`\`
`;
}

export function registerEditCommand(
  context: vscode.ExtensionContext,
  client: () => BridgeClient,
  modelName: () => string
): void {
  const provider = new EditContentProvider();
  context.subscriptions.push(
    vscode.workspace.registerTextDocumentContentProvider(SCHEME, provider),
    vscode.commands.registerCommand("copilotBridge.editSelection", () => void editSelection(client, modelName, provider))
  );
}

async function editSelection(
  client: () => BridgeClient,
  modelName: () => string,
  provider: EditContentProvider
): Promise<void> {
  const editor = vscode.window.activeTextEditor;
  if (!editor || editor.selection.isEmpty) {
    vscode.window.showInformationMessage("Copilot Bridge: Select some code first.");
    return;
  }

  const document = editor.document;
  const selection = editor.selection;
  const originalCode = document.getText(selection);
  const language = document.languageId;
  const fileName = vscode.workspace.asRelativePath(document.uri);
  const startLine = selection.start.line + 1;
  const endLine = selection.end.line + 1;

  const instruction = await vscode.window.showInputBox({
    prompt: "What would you like Copilot to do with the selected code?",
    placeHolder: "e.g. Add type hints",
  });
  if (!instruction) {
    return;
  }

  const prompt = buildPrompt({ language, fileName, startLine, endLine, instruction, code: originalCode });

  let response: string;
  try {
    response = await vscode.window.withProgress(
      { location: vscode.ProgressLocation.Notification, title: "Copilot Bridge: Editing…" },
      () => client().generate(modelName(), prompt)
    );
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    vscode.window.showErrorMessage(`Copilot Bridge: Edit failed — ${message}`);
    return;
  }

  const editedCode = extractEditedCode(response);
  if (editedCode === null) {
    vscode.window.showWarningMessage(
      "Copilot Bridge: The reply didn't contain a single clean code block. Check the chat view instead."
    );
    return;
  }

  const startOffset = document.offsetAt(selection.start);
  const endOffset = document.offsetAt(selection.end);
  const fullText = document.getText();
  const proposedFullText = fullText.slice(0, startOffset) + editedCode + fullText.slice(endOffset);

  const virtualUri = vscode.Uri.parse(`${SCHEME}:${document.uri.path}?${Date.now()}`);
  provider.set(virtualUri, proposedFullText);

  await vscode.commands.executeCommand(
    "vscode.diff",
    document.uri,
    virtualUri,
    `Copilot Edit: ${fileName}`
  );

  const choice = await vscode.window.showInformationMessage(
    "Copilot suggested an edit.",
    "Apply",
    "Discard"
  );
  if (choice !== "Apply") {
    return;
  }

  // 送信後に元の範囲が書き換えられていたら適用しない(上書き事故を防ぐ)
  if (document.getText(selection) !== originalCode) {
    vscode.window.showWarningMessage(
      "Copilot Bridge: The original code changed since the edit was requested; not applying."
    );
    return;
  }

  const edit = new vscode.WorkspaceEdit();
  edit.replace(document.uri, selection, editedCode);
  await vscode.workspace.applyEdit(edit);
}
