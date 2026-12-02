import * as vscode from "vscode";

const TERMINAL_NAME = "MS Copilot Bridge";

function getConfig() {
  return vscode.workspace.getConfiguration("msCopilotBridge");
}

function portFromApiBase(apiBase: string): string {
  try {
    const url = new URL(apiBase);
    return url.port || "80";
  } catch {
    return "11434";
  }
}

function findTerminal(): vscode.Terminal | undefined {
  return vscode.window.terminals.find((t) => t.name === TERMINAL_NAME);
}

export function startServer(): void {
  const config = getConfig();
  const bridgeDir = config.get<string>("bridgeDir", "");
  const profileDir = config.get<string>("profileDir", "");
  const maxInputChars = config.get<number>("maxInputChars", 0);
  const apiBase = config.get<string>("apiBase", "http://localhost:11434");
  const port = portFromApiBase(apiBase);

  let terminal = findTerminal();
  if (!terminal) {
    terminal = vscode.window.createTerminal({ name: TERMINAL_NAME });
  }
  terminal.show();

  if (bridgeDir) {
    terminal.sendText(`cd "${bridgeDir}"`);
  }
  const profilePrefix = profileDir ? `PROFILE_DIR="${profileDir}" ` : "";
  const maxInputPrefix = maxInputChars > 0 ? `MAX_INPUT_CHARS=${Math.floor(maxInputChars)} ` : "";
  terminal.sendText(
    `${profilePrefix}${maxInputPrefix}uv run uvicorn mscopilot_bridge.server.app:app --host 127.0.0.1 --port ${port}`
  );
}

export function stopServer(): void {
  const terminal = findTerminal();
  if (!terminal) {
    vscode.window.showInformationMessage("MS Copilot Bridge: Server is not running");
    return;
  }
  terminal.sendText("\x03", false);
}

export function showLogs(): void {
  const terminal = findTerminal();
  if (!terminal) {
    vscode.window.showInformationMessage("MS Copilot Bridge: Server is not running");
    return;
  }
  terminal.show();
}
