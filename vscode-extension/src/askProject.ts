import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { EditContentProvider, friendlyErrorMessage, showDiffAndApply } from "./edit";
import { gatherAllWorkspaceFiles, openAsTextFiles, wholeFileRange } from "./editMultipleFiles";
import { PendingActionHost } from "./pendingActionHost";

const FILE_BLOCK_RE = /###\s*FILE:\s*(.+?)\s*\n```[\w+-]*\r?\n([\s\S]*?)```/g;

// サーバーのMAX_INPUT_CHARS(既定10000)を超えないよう、指示文のテンプレート分の
// 余裕(約800文字)を差し引いた上で、さらに安全マージンを持たせる
const MAX_CHUNK_CHARS = 6000;

// この数を超えてMS Copilotとの往復が必要になる場合は、時間がかかる上に、
// 会話が長くなるほど複雑な最終質問への応答にも時間がかかり
// RESPONSE_TIMEOUT_S(既定180秒)で諦めてしまう(その後Chrome上では生成が
// 完了していても、こちらでは空で返る)ことがあるため、事前に確認を挟む。
const MAX_CHUNKS_WITHOUT_CONFIRM = 3;

interface ProjectFile {
  relPath: string;
  languageId: string;
  content: string;
}

interface FileBlock {
  relPath: string;
  content: string;
}

function renderFileSections(files: ProjectFile[]): string {
  return files.map((f) => `File (${f.relPath}):\n\`\`\`${f.languageId}\n${f.content}\n\`\`\``).join("\n\n");
}

function chunkFiles(files: ProjectFile[], maxChars: number): ProjectFile[][] {
  const chunks: ProjectFile[][] = [];
  let current: ProjectFile[] = [];
  let currentSize = 0;
  for (const file of files) {
    const size = file.relPath.length + file.content.length + 20;
    if (current.length > 0 && currentSize + size > maxChars) {
      chunks.push(current);
      current = [];
      currentSize = 0;
    }
    current.push(file);
    currentSize += size;
  }
  if (current.length > 0) {
    chunks.push(current);
  }
  return chunks;
}

function buildPrimingPrompt(files: ProjectFile[], part: number, total: number): string {
  return `This is part ${part} of ${total} of a project's files. Just briefly acknowledge receiving them —
do not answer any question yet. More files and the actual request will follow in later messages.

[Project files, part ${part}/${total}]
${renderFileSections(files)}
`;
}

function buildFinalPrompt(files: ProjectFile[], instruction: string, part: number, total: number): string {
  const partLabel = total > 1 ? ` (part ${part}/${total}, final)` : "";
  return `You are helping with the project described across this conversation${partLabel}. Answer the request below
using the full content of all the files you've seen (including earlier messages in this conversation).

- If the request is just a question and does not require creating or changing any file, answer in plain text only (no code blocks, no "### FILE:" markers).
- If the request requires creating a new file or changing an existing one, output each such file as:
### FILE: <relative path>
\`\`\`<language>
<the file's entire new content>
\`\`\`
  Use an appropriate new relative path and filename if creating a new file. If you output any "### FILE:" blocks, output nothing else (no other explanation).

[Request]
${instruction}

[Project files${partLabel}]
${renderFileSections(files)}
`;
}

// このファイル自体(プロンプトのテンプレート文字列)が"### FILE: <relative path>"を
// 含むため、MS Copilotが「プロジェクトの説明」としてこのコードを引用すると、
// それを誤って本物のファイル作成指示として検出してしまう。プレースホルダーらしき
// パス(< > 等を含む)は無視する。
function isPlausibleRelPath(relPath: string): boolean {
  if (!relPath || relPath.length > 260) {
    return false;
  }
  if (/[<>:"|?*]/.test(relPath)) {
    return false;
  }
  return !relPath.includes("..");
}

function parseFileBlocks(response: string): FileBlock[] {
  return [...response.matchAll(FILE_BLOCK_RE)]
    .map((m) => ({ relPath: m[1], content: m[2] }))
    .filter((block) => isPlausibleRelPath(block.relPath));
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

    const chunks = chunkFiles(files, MAX_CHUNK_CHARS);

    if (chunks.length > MAX_CHUNKS_WITHOUT_CONFIRM) {
      const choice = await vscode.window.showWarningMessage(
        `MS Copilot Bridge: This project needs ${chunks.length} separate messages to MS Copilot, which will take a while ` +
          "and may time out (RESPONSE_TIMEOUT_S) or produce an unreliable/empty answer once the conversation gets this " +
          "long. Consider asking about specific files instead (Edit Multiple Files), or increase RESPONSE_TIMEOUT_S " +
          '(e.g. "RESPONSE_TIMEOUT_S=600 make server"). Continue anyway?',
        "Continue",
        "Cancel"
      );
      if (choice !== "Continue") {
        return;
      }
    }

    let response: string;
    try {
      response = await vscode.window.withProgress(
        { location: vscode.ProgressLocation.Notification, title: "MS Copilot Bridge: Thinking…" },
        async (progress) => {
          let last = "";
          for (let i = 0; i < chunks.length; i++) {
            const isLast = i === chunks.length - 1;
            if (chunks.length > 1) {
              progress.report({ message: `Sending files (${i + 1}/${chunks.length})…` });
            }
            const chunkPrompt = isLast
              ? buildFinalPrompt(chunks[i], instruction, i + 1, chunks.length)
              : buildPrimingPrompt(chunks[i], i + 1, chunks.length);
            last = await client().chatOnce(modelName(), [{ role: "user", content: chunkPrompt }]);
          }
          return last;
        }
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      vscode.window.showErrorMessage(`MS Copilot Bridge: Request failed — ${friendlyErrorMessage(message)}`);
      return;
    }

    if (!response.trim()) {
      vscode.window.showWarningMessage("MS Copilot Bridge: MS Copilot's reply was empty. Try again.");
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
