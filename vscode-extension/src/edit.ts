import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { extractEditedCode } from "./codeExtract";
import { PendingActionHost } from "./pendingActionHost";

const SCHEME = "mscopilot-bridge-edit";

export function friendlyErrorMessage(message: string): string {
  if (message.includes("MAX_INPUT_CHARS")) {
    return `${message} — try increasing the "msCopilotBridge.maxInputChars" setting and restarting the server (or start it with e.g. "MAX_INPUT_CHARS=50000 make server"), or send fewer files.`;
  }
  return message;
}

export function withThinkingProgress<T>(
  fn: (progress: vscode.Progress<{ message?: string }>) => Thenable<T>
): Thenable<T> {
  return vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "MS Copilot Bridge: Thinking…" },
    fn
  );
}

export class EditContentProvider implements vscode.TextDocumentContentProvider {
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

export function createEditContentProvider(context: vscode.ExtensionContext): EditContentProvider {
  const provider = new EditContentProvider();
  context.subscriptions.push(vscode.workspace.registerTextDocumentContentProvider(SCHEME, provider));
  return provider;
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

export async function requestEdit(
  client: BridgeClient,
  model: string,
  document: vscode.TextDocument,
  range: vscode.Range,
  instruction: string
): Promise<string | null> {
  const language = document.languageId;
  const fileName = vscode.workspace.asRelativePath(document.uri);
  const startLine = range.start.line + 1;
  const endLine = range.end.line + 1;
  const code = document.getText(range);

  const prompt = buildPrompt({ language, fileName, startLine, endLine, instruction, code });

  let response: string;
  try {
    response = await withThinkingProgress(() => client.generate(model, prompt));
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    vscode.window.showErrorMessage(`MS Copilot Bridge: Edit failed — ${friendlyErrorMessage(message)}`);
    return null;
  }

  const editedCode = extractEditedCode(response);
  if (editedCode === null) {
    vscode.window.showWarningMessage(
      "MS Copilot Bridge: The reply did not contain a single clean code block. Check the chat view instead."
    );
    return null;
  }
  return editedCode;
}

/**
 * 元ファイルの range を newCode に差し替えた全文を仮想ドキュメントとして
 * diff表示し、「Apply」が選ばれたら実際に適用する。編集・エラー修正・
 * コードブロックの「置き換え」が共通で使う。
 */
export async function showDiffAndApply(
  provider: EditContentProvider,
  document: vscode.TextDocument,
  range: vscode.Range,
  newCode: string,
  title: string
): Promise<void> {
  const originalText = document.getText(range);
  const startOffset = document.offsetAt(range.start);
  const endOffset = document.offsetAt(range.end);
  const fullText = document.getText();
  const proposedFullText = fullText.slice(0, startOffset) + newCode + fullText.slice(endOffset);

  const virtualUri = vscode.Uri.parse(`${SCHEME}:${document.uri.path}?${Date.now()}`);
  provider.set(virtualUri, proposedFullText);

  await vscode.commands.executeCommand("vscode.diff", document.uri, virtualUri, title);

  try {
    const choice = await vscode.window.showInformationMessage("MS Copilot suggested an edit.", "Apply", "Discard");
    if (choice !== "Apply") {
      return;
    }

    // 送信後に元の範囲が書き換えられていたら適用しない(上書き事故を防ぐ)
    if (document.getText(range) !== originalText) {
      vscode.window.showWarningMessage(
        "MS Copilot Bridge: The original code changed since the edit was requested; not applying."
      );
      return;
    }

    const edit = new vscode.WorkspaceEdit();
    edit.replace(document.uri, range, newCode);
    await vscode.workspace.applyEdit(edit);
  } finally {
    // Apply/Discardのどちらでも、ユーザーが手動で閉じる手間をなくすため自動で閉じる
    await closeDiffTab(virtualUri);
  }
}

function closeDiffTab(virtualUri: vscode.Uri): Thenable<unknown> {
  for (const group of vscode.window.tabGroups.all) {
    for (const tab of group.tabs) {
      if (tab.input instanceof vscode.TabInputTextDiff && tab.input.modified.toString() === virtualUri.toString()) {
        return vscode.window.tabGroups.close(tab);
      }
    }
  }
  return Promise.resolve();
}

export function registerEditCommand(
  context: vscode.ExtensionContext,
  provider: EditContentProvider,
  client: () => BridgeClient,
  modelName: () => string,
  chatViewProvider: PendingActionHost
): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("msCopilotBridge.editSelection", () =>
      editSelection(client, modelName, provider, chatViewProvider)
    )
  );
}

function editSelection(
  client: () => BridgeClient,
  modelName: () => string,
  provider: EditContentProvider,
  chatViewProvider: PendingActionHost
): void {
  const editor = vscode.window.activeTextEditor;
  if (!editor || editor.selection.isEmpty) {
    vscode.window.showInformationMessage("MS Copilot Bridge: Select some code first.");
    return;
  }

  const document = editor.document;
  const selection = editor.selection;
  const fileName = vscode.workspace.asRelativePath(document.uri);

  chatViewProvider.beginPendingAction(
    `Edit ${fileName} (lines ${selection.start.line + 1}-${selection.end.line + 1})`,
    async (instruction) => {
      const editedCode = await requestEdit(client(), modelName(), document, selection, instruction);
      if (editedCode === null) {
        return;
      }
      await showDiffAndApply(provider, document, selection, editedCode, `MS Copilot Edit: ${fileName}`);
    }
  );
}

class FixCodeActionProvider implements vscode.CodeActionProvider {
  static readonly providedCodeActionKinds = [vscode.CodeActionKind.QuickFix];

  provideCodeActions(
    document: vscode.TextDocument,
    range: vscode.Range,
    context: vscode.CodeActionContext
  ): vscode.CodeAction[] {
    if (context.diagnostics.length === 0) {
      return [];
    }
    const diagnostic = context.diagnostics[0];
    const action = new vscode.CodeAction("Fix with MS Copilot", vscode.CodeActionKind.QuickFix);
    action.diagnostics = [diagnostic];
    action.command = {
      command: "msCopilotBridge.fixDiagnostic",
      title: "Fix with MS Copilot",
      arguments: [document.uri, diagnostic.range, diagnostic.message],
    };
    return [action];
  }
}

export function registerFixCommand(
  context: vscode.ExtensionContext,
  provider: EditContentProvider,
  client: () => BridgeClient,
  modelName: () => string,
  fixContextLines: () => number
): void {
  context.subscriptions.push(
    vscode.languages.registerCodeActionsProvider(
      { pattern: "**/*" },
      new FixCodeActionProvider(),
      { providedCodeActionKinds: FixCodeActionProvider.providedCodeActionKinds }
    ),
    vscode.commands.registerCommand(
      "msCopilotBridge.fixDiagnostic",
      (uri: vscode.Uri, range: vscode.Range, message: string) =>
        void fixDiagnostic(client, modelName, provider, fixContextLines, uri, range, message)
    )
  );
}

export function expandRangeByContextLines(
  document: vscode.TextDocument,
  range: vscode.Range,
  contextLines: number
): vscode.Range {
  const startLine = Math.max(0, range.start.line - contextLines);
  const endLine = Math.min(document.lineCount - 1, range.end.line + contextLines);
  return new vscode.Range(new vscode.Position(startLine, 0), document.lineAt(endLine).range.end);
}

async function fixDiagnostic(
  client: () => BridgeClient,
  modelName: () => string,
  provider: EditContentProvider,
  fixContextLines: () => number,
  uri: vscode.Uri,
  range: vscode.Range,
  diagnosticMessage: string
): Promise<void> {
  const document = await vscode.workspace.openTextDocument(uri);
  const expandedRange = expandRangeByContextLines(document, range, fixContextLines());

  const instruction = `Fix the following error:\n${diagnosticMessage}`;
  const fileName = vscode.workspace.asRelativePath(uri);

  const editedCode = await requestEdit(client(), modelName(), document, expandedRange, instruction);
  if (editedCode === null) {
    return;
  }

  await showDiffAndApply(provider, document, expandedRange, editedCode, `MS Copilot Fix: ${fileName}`);
}
