// クリップボードのエラーメッセージから対象ファイル・行を特定して修正する

import * as path from "path";
import * as vscode from "vscode";
import { BridgeClient } from "./api";
import { EditContentProvider, expandRangeByContextLines, requestEdit, showDiffAndApply } from "./edit";
import { extractErrorLocations } from "./errorLocation";

// これらの配下にあるパスは依存ライブラリ等とみなし、修正対象から除外する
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
]);

interface ResolvedLocation {
  uri: vscode.Uri;
  line: number;
  relativePath: string;
}

function isExcluded(relativePath: string): boolean {
  return relativePath.split(path.sep).some((segment) => EXCLUDED_DIR_NAMES.has(segment));
}

/** ワークスペース内に実在するファイルだけに絞り込む(相対パス・絶対パスどちらも試す)。 */
async function resolveLocations(
  errorText: string,
  folders: readonly vscode.WorkspaceFolder[]
): Promise<ResolvedLocation[]> {
  const candidates = extractErrorLocations(errorText);
  const resolved: ResolvedLocation[] = [];
  const seen = new Set<string>();

  for (const candidate of candidates) {
    const uris: vscode.Uri[] = [];
    if (path.isAbsolute(candidate.filePath)) {
      uris.push(vscode.Uri.file(candidate.filePath));
    } else {
      for (const folder of folders) {
        uris.push(vscode.Uri.joinPath(folder.uri, candidate.filePath));
      }
    }

    for (const uri of uris) {
      try {
        await vscode.workspace.fs.stat(uri);
      } catch {
        continue;
      }
      const relativePath = vscode.workspace.asRelativePath(uri, false);
      if (isExcluded(relativePath)) {
        continue;
      }
      const key = `${uri.toString()}:${candidate.line}`;
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      resolved.push({ uri, line: candidate.line, relativePath });
    }
  }

  return resolved;
}

export function registerFixFromErrorCommand(
  context: vscode.ExtensionContext,
  provider: EditContentProvider,
  client: () => BridgeClient,
  modelName: () => string,
  fixContextLines: () => number
): void {
  context.subscriptions.push(
    vscode.commands.registerCommand(
      "msCopilotBridge.fixFromError",
      () => void fixFromError(client, modelName, provider, fixContextLines)
    )
  );
}

async function fixFromError(
  client: () => BridgeClient,
  modelName: () => string,
  provider: EditContentProvider,
  fixContextLines: () => number
): Promise<void> {
  const errorText = await vscode.env.clipboard.readText();
  if (!errorText.trim()) {
    vscode.window.showInformationMessage(
      "MS Copilot Bridge: Copy an error message to the clipboard first."
    );
    return;
  }

  const folders = vscode.workspace.workspaceFolders ?? [];
  const locations = await resolveLocations(errorText, folders);
  if (locations.length === 0) {
    vscode.window.showWarningMessage(
      "MS Copilot Bridge: Couldn't find a matching file in the workspace. Try Edit Selection instead."
    );
    return;
  }

  let target = locations[0];
  if (locations.length > 1) {
    const picked = await vscode.window.showQuickPick(
      locations.map((loc) => ({ label: `${loc.relativePath}:${loc.line + 1}`, location: loc })),
      { placeHolder: "Which file does this error point to?" }
    );
    if (!picked) {
      return;
    }
    target = picked.location;
  }

  const document = await vscode.workspace.openTextDocument(target.uri);
  await vscode.window.showTextDocument(document);
  const pointRange = new vscode.Range(target.line, 0, target.line, 0);
  const expandedRange = expandRangeByContextLines(document, pointRange, fixContextLines());

  const instruction = `Fix the following error:\n${errorText}`;

  const editedCode = await requestEdit(client(), modelName(), document, expandedRange, instruction);
  if (editedCode === null) {
    return;
  }

  await showDiffAndApply(provider, document, expandedRange, editedCode, `MS Copilot Fix: ${target.relativePath}`);
}
