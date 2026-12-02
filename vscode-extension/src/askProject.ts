// ワークスペース全体を自動でコンテキストにして、質問・新規ファイル作成・既存ファイル編集に対応する

import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { EditContentProvider, showDiffAndApply } from "./edit";
import { gatherAllWorkspaceFiles, openAsTextFiles, wholeFileRange } from "./editMultipleFiles";
import { PendingActionHost } from "./pendingActionHost";

const FILE_BLOCK_RE = /###\s*FILE:\s*(.+?)\s*\n```[\w+-]*\r?\n([\s\S]*?)```/g;

interface FileBlock {
  relPath: string;
  content: string;
}

function buildPrompt(
  files: { relPath: string; languageId: string; content: string }[],
  instruction: string
): string {
  const fileSections = files
    .map((f) => `File (${f.relPath}):\n\`\`\`${f.languageId}\n${f.content}\n\`\`\``)
    .join("\n\n");

  return `You are helping with the project below. Answer the request using the full content of its files given below.

- If the request is just a question and does not require creating or changing any file, answer in plain text only (no code blocks, no "### FILE:" markers).
- If the request requires creating a new file or changing an existing one, output each such file as:
### FILE: <relative path>
\`\`\`<language>
<the file's entire new content>
\`\`\`
  Use an appropriate new relative path and filename if creating a new file. If you output any "### FILE:" blocks, output nothing else (no other explanation).

[Request]
${instruction}

[Project files]
${fileSections}
`;
}

function parseFileBlocks(response: string): FileBlock[] {
  return [...response.matchAll(FILE_BLOCK_RE)].map((m) => ({ relPath: m[1], content: m[2] }));
}

async function showAnswer(instruction: string, answer: string): Promise<void> {
  const doc = await vscode.workspace.openTextDocument({
    content: `## Question\n\n${instruction}\n\n## Answer\n\n${answer}`,
    language: "markdown",
  });
  await vscode.window.showTextDocument(doc);
}

async function applyFileBlock(provider: EditContentProvider, block: FileBlock): Promise<void> {
  const folders = vscode.workspace.workspaceFolders ?? [];
  if (folders.length === 0) {
    return;
  }
  const uri = vscode.Uri.joinPath(folders[0].uri, block.relPath);

  let exists = true;
  try {
    await vscode.workspace.fs.stat(uri);
  } catch {
    exists = false;
  }

  if (!exists) {
    const choice = await vscode.window.showInformationMessage(
      `MS Copilot wants to create ${block.relPath}.`,
      "Create",
      "Skip"
    );
    if (choice !== "Create") {
      return;
    }
    const edit = new vscode.WorkspaceEdit();
    edit.createFile(uri, { contents: Buffer.from(block.content, "utf-8"), overwrite: false });
    await vscode.workspace.applyEdit(edit);
    await vscode.window.showTextDocument(uri);
    return;
  }

  const document = await vscode.workspace.openTextDocument(uri);
  await showDiffAndApply(provider, document, wholeFileRange(document), block.content, `MS Copilot Edit: ${block.relPath}`);
}

export function registerAskProjectCommand(
  context: vscode.ExtensionContext,
  provider: EditContentProvider,
  client: () => BridgeClient,
  modelName: () => string,
  chatViewProvider: PendingActionHost
): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("msCopilotBridge.askProject", () =>
      void askProject(client, modelName, provider, chatViewProvider)
    )
  );
}

async function askProject(
  client: () => BridgeClient,
  modelName: () => string,
  provider: EditContentProvider,
  chatViewProvider: PendingActionHost
): Promise<void> {
  const targetUris = await gatherAllWorkspaceFiles();
  if (targetUris === null) {
    return;
  }

  chatViewProvider.beginPendingAction(`Ask about project (${targetUris.length} file(s))`, async (instruction) => {
    const { files: opened, skipped } = await openAsTextFiles(targetUris);
    if (skipped.length > 0) {
      vscode.window.showWarningMessage(
        `MS Copilot Bridge: Skipped ${skipped.length} file(s) that couldn't be opened as text: ${skipped.join(", ")}`
      );
    }
    if (opened.length === 0) {
      throw new Error("No files could be opened as text.");
    }

    const files = opened.map(({ uri, document }) => ({
      relPath: vscode.workspace.asRelativePath(uri),
      languageId: document.languageId,
      content: document.getText(),
    }));

    const prompt = buildPrompt(files, instruction);

    let response: string;
    try {
      response = await vscode.window.withProgress(
        { location: vscode.ProgressLocation.Notification, title: "MS Copilot Bridge: Thinking…" },
        () => client().chatOnce(modelName(), [{ role: "user", content: prompt }])
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      vscode.window.showErrorMessage(`MS Copilot Bridge: Request failed — ${message}`);
      return;
    }

    const fileBlocks = parseFileBlocks(response);
    if (fileBlocks.length === 0) {
      await showAnswer(instruction, response);
      return;
    }

    for (const block of fileBlocks) {
      await applyFileBlock(provider, block);
    }
  });
}
