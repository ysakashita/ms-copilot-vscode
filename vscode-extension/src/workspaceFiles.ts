import * as path from "path";

// .gitignore/files.exclude等で既に除外されていても、依存ライブラリ等は念のため二重に除外する
export const EXCLUDED_DIR_NAMES = new Set([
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
export const EXCLUDED_FILE_NAMES = new Set([
  "uv.lock",
  "package-lock.json",
  "yarn.lock",
  "pnpm-lock.yaml",
  "Cargo.lock",
  "composer.lock",
  "Gemfile.lock",
]);

export function isExcludedPath(relativePath: string): boolean {
  if (EXCLUDED_FILE_NAMES.has(path.basename(relativePath))) {
    return true;
  }
  return relativePath.split(path.sep).some((segment) => EXCLUDED_DIR_NAMES.has(segment));
}
