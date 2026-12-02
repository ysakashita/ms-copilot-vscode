// エラーメッセージからファイルパス・行番号を言語を問わず抜き出す

export interface ErrorLocation {
  filePath: string;
  /** 0-indexed */
  line: number;
}

// 言語ごとのスタックトレース/コンパイルエラーの代表的な形式。
// どの言語でも「ファイルパス + 行番号」が含まれることを利用し、
// 実際にワークスペース内に存在するパスだけを後段でフィルタする。
const PATTERNS: RegExp[] = [
  // Python: File "path/to/file.py", line 42
  /File "([^"]+)", line (\d+)/g,
  // Node.js/JS/TS stack trace: at func (path/to/file.js:42:10)
  /\(([^():\s]+):(\d+):\d+\)/g,
  // Go/Rust/tsc/eslint等: path/to/file.go:42:10:
  /([^\s():]+\.[A-Za-z]+):(\d+):\d+:/g,
  // Java: at com.example.Foo.bar(Foo.java:42)
  /\(([^():\s]+\.java):(\d+)\)/g,
  // C#: in C:\path\File.cs:line 42
  /in ([^\s:]+\.cs):line (\d+)/g,
];

export function extractErrorLocations(errorText: string): ErrorLocation[] {
  const results: ErrorLocation[] = [];
  const seen = new Set<string>();

  for (const pattern of PATTERNS) {
    for (const match of errorText.matchAll(pattern)) {
      const filePath = match[1];
      const line = Number(match[2]) - 1;
      if (!filePath || Number.isNaN(line) || line < 0) {
        continue;
      }
      const key = `${filePath}:${line}`;
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      results.push({ filePath, line });
    }
  }

  return results;
}
