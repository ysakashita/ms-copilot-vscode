import * as path from "path";
import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { extractCodeBlocks } from "./codeExtract";
import { EditContentProvider, friendlyErrorMessage, showDiffAndApply } from "./edit";
import { PendingActionHost } from "./pendingActionHost";

interface TargetFile {
  uri: vscode.Uri;
  document: vscode.TextDocument;
}

// .gitignore/files.exclude等で既に除外されていても、依存ライブラリ等は念のため二重に除外する
const EXCLUDED_DIR_NAMES = new Set([
  "node_modules",
  "site-packages",
  "vendor",
  ".venv",
  "venv",
  "dist",
  "build",
  "out",
  "target",
  "bin",
  "obj",
  ".git",
  "__pycache__",
  ".pytest_cache",
]);

// ロックファイルは自動生成された巨大なテキストで、プロジェクトの説明には不要なことが多い
const EXCLUDED_FILE_NAMES = new Set([
  "uv.lock",
  "package-lock.json",
  "yarn.lock",
  "pnpm-lock.yaml",
  "Cargo.lock",
  "composer.lock",
  "Gemfile.lock",
]);

// 1回のプロンプトに大量のファイルを詰め込むと文字数制限に達したり、結果の質が落ちたりするため確認を挟む
const FILE_COUNT_CONFIRM_THRESHOLD = 20;

// これより大きい単一ファイルは、それだけでMAX_INPUT_CHARS(既定10000)を超えて必ず
// 失敗するため読み飛ばす(askProject.tsのチャンク予算6000+テンプレート分も考慮して
// 十分小さい値にする)。
const MAX_SINGLE_FILE_CHARS = 8000;

function isExcludedPath(relativePath: string): boolean {
  if (EXCLUDED_FILE_NAMES.has(path.basename(relativePath))) {
    return true;
  }
  return relativePath.split(path.sep).some((segment) => EXCLUDED_DIR_NAMES.has(segment));
}

async function filterToFiles(uris: vscode.Uri[]): Promise<vscode.Uri[]> {
  const result: vscode.Uri[] = [];
  const seen = new Set<string>();
  for (const uri of uris) {
    const key = uri.toString();
    if (seen.has(key) || isExcludedPath(vscode.workspace.asRelativePath(uri, false))) {
      continue;
    }
    seen.add(key);
    try {
      const stat = await vscode.workspace.fs.stat(uri);
      if (stat.type === vscode.FileType.File) {
        result.push(uri);
      }
    } catch {
      // 存在しない・アクセスできないパスは無視する
    }
  }
  return result;
}

async function resolveTargetFiles(uri: vscode.Uri | undefined, uris: vscode.Uri[] | undefined): Promise<vscode.Uri[]> {
  const explicit = uris && uris.length > 0 ? uris : uri ? [uri] : [];
  if (explicit.length > 0) {
    return filterToFiles(explicit);
  }

  const openUris = new Map<string, vscode.Uri>();
  for (const group of vscode.window.tabGroups.all) {
    for (const tab of group.tabs) {
      if (tab.input instanceof vscode.TabInputText) {
        openUris.set(tab.input.uri.toString(), tab.input.uri);
      }
    }
  }
  if (openUris.size === 0) {
    vscode.window.showInformationMessage(
      "MS Copilot Bridge: No files to pick from. Select files in the Explorer or open some editors first."
    );
    return [];
  }

  const items = [...openUris.values()].map((u) => ({
    label: vscode.workspace.asRelativePath(u),
    uri: u,
  }));
  const picked = await vscode.window.showQuickPick(items, {
    canPickMany: true,
    placeHolder: "Select the files to edit together",
  });
  if (!picked || picked.length === 0) {
    return [];
  }
  return filterToFiles(picked.map((p) => p.uri));
}

function buildMultiFilePrompt(files: TargetFile[], instruction: string): string {
  const fileSections = files
    .map((f, i) => {
      const relPath = vscode.workspace.asRelativePath(f.uri);
      const lang = f.document.languageId;
      const content = f.document.getText();
      return `File ${i + 1} (${relPath}):\n\`\`\`${lang}\n${content}\n\`\`\``;
    })
    .join("\n\n");

  return `Rewrite the following ${files.length} files according to the instructions below.
Return exactly ${files.length} code block(s), one per file, in the same order as given below,
and nothing else (no explanations, no file names, no extra text before, between, or after the blocks).

[Instruction]
${instruction}

[Files]
${fileSections}
`;
}

async function requestMultiFileEdits(
  client: BridgeClient,
  model: string,
  files: TargetFile[],
  instruction: string
): Promise<string[] | null> {
  const prompt = buildMultiFilePrompt(files, instruction);

  let response: string;
  try {
    response = await vscode.window.withProgress(
      { location: vscode.ProgressLocation.Notification, title: "MS Copilot Bridge: Thinking…" },
      () => client.generate(model, prompt)
    );
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    vscode.window.showErrorMessage(`MS Copilot Bridge: Edit failed — ${friendlyErrorMessage(message)}`);
    return null;
  }

  // サーバー側(EXTRACT_CODE_FOR_EDIT)が先頭の開始フェンス行を取り除いているため、
  // 1ファイル目の開始フェンスを復元してから、通常のコードブロック抽出にかける。
  const blocks = extractCodeBlocks("```\n" + response);
  if (blocks.length !== files.length) {
    vscode.window.showWarningMessage(
      `MS Copilot Bridge: Expected ${files.length} code block(s) in the reply but got ${blocks.length}. Check the chat view instead.`
    );
    return null;
  }
  return blocks;
}

/**
 * バイナリ等で開けないファイルが1つでもあると全体が静かに失敗してしまう
 * (待っているのかエラーなのか分からなくなる)ため、開けないものは読み飛ばして続行する。
 */
export async function openAsTextFiles(uris: vscode.Uri[]): Promise<{ files: TargetFile[]; skipped: string[] }> {
  const files: TargetFile[] = [];
  const skipped: string[] = [];
  for (const uri of uris) {
    try {
      const document = await vscode.workspace.openTextDocument(uri);
      if (document.getText().length > MAX_SINGLE_FILE_CHARS) {
        skipped.push(`${vscode.workspace.asRelativePath(uri)} (too large)`);
        continue;
      }
      files.push({ uri, document });
    } catch {
      skipped.push(vscode.workspace.asRelativePath(uri));
    }
  }
  return { files, skipped };
}

export function wholeFileRange(document: vscode.TextDocument): vscode.Range {
  return new vscode.Range(new vscode.Position(0, 0), document.lineAt(document.lineCount - 1).range.end);
}

export async function gatherAllWorkspaceFiles(): Promise<vscode.Uri[] | null> {
  if (!vscode.workspace.workspaceFolders || vscode.workspace.workspaceFolders.length === 0) {
    vscode.window.showInformationMessage("MS Copilot Bridge: Open a folder first.");
    return null;
  }

  // exclude を省略することで files.exclude/search.exclude/.gitignore を自動的に尊重する
  const found = await vscode.workspace.findFiles("**/*");
  const targetUris = await filterToFiles(found);
  if (targetUris.length === 0) {
    vscode.window.showWarningMessage("MS Copilot Bridge: No files found in the workspace.");
    return null;
  }

  if (targetUris.length > FILE_COUNT_CONFIRM_THRESHOLD) {
    const choice = await vscode.window.showWarningMessage(
      `MS Copilot Bridge: This will send ${targetUris.length} files in one request, which may exceed the input limit or produce a poor result. Continue?`,
      "Continue",
      "Cancel"
    );
    if (choice !== "Continue") {
      return null;
    }
  }

  return targetUris;
}

function promptInstructionAndEdit(
  client: () => BridgeClient,
  modelName: () => string,
  provider: EditContentProvider,
  chatViewProvider: PendingActionHost,
  targetUris: vscode.Uri[]
): void {
  if (targetUris.length === 0) {
    return;
  }

  const label = `Edit ${targetUris.length} file(s): ${targetUris
    .map((u) => vscode.workspace.asRelativePath(u))
    .join(", ")}`;

  chatViewProvider.beginPendingAction(label, async (instruction) => {
    const { files, skipped } = await openAsTextFiles(targetUris);
    if (skipped.length > 0) {
      vscode.window.showWarningMessage(
        `MS Copilot Bridge: Skipped ${skipped.length} file(s) that couldn't be opened as text: ${skipped.join(", ")}`
      );
    }
    if (files.length === 0) {
      throw new Error("No files could be opened as text.");
    }

    const editedContents = await requestMultiFileEdits(client(), modelName(), files, instruction);
    if (editedContents === null) {
      return;
    }

    for (let i = 0; i < files.length; i++) {
      const { uri: fileUri, document } = files[i];
      const relPath = vscode.workspace.asRelativePath(fileUri);
      await showDiffAndApply(provider, document, wholeFileRange(document), editedContents[i], `MS Copilot Edit: ${relPath}`);
    }
  });
}

export function registerEditMultipleFilesCommand(
  context: vscode.ExtensionContext,
  provider: EditContentProvider,
  client: () => BridgeClient,
  modelName: () => string,
  chatViewProvider: PendingActionHost
): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("msCopilotBridge.editMultipleFiles", (uri?: vscode.Uri, uris?: vscode.Uri[]) =>
      void (async () => {
        const targetUris = await resolveTargetFiles(uri, uris);
        promptInstructionAndEdit(client, modelName, provider, chatViewProvider, targetUris);
      })()
    ),
    vscode.commands.registerCommand("msCopilotBridge.editAllFiles", () =>
      void editAllFiles(client, modelName, provider, chatViewProvider)
    )
  );
}

async function editAllFiles(
  client: () => BridgeClient,
  modelName: () => string,
  provider: EditContentProvider,
  chatViewProvider: PendingActionHost
): Promise<void> {
  const targetUris = await gatherAllWorkspaceFiles();
  if (targetUris === null) {
    return;
  }
  promptInstructionAndEdit(client, modelName, provider, chatViewProvider, targetUris);
}
