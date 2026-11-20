import * as esbuild from "esbuild";

const watch = process.argv.includes("--watch");

const extensionOptions = {
  entryPoints: ["src/extension.ts"],
  bundle: true,
  outfile: "dist/extension.js",
  external: ["vscode"],
  format: "cjs",
  platform: "node",
  sourcemap: true,
  minify: !watch,
};

const webviewOptions = {
  entryPoints: ["src/webview/main.ts"],
  bundle: true,
  outfile: "dist/webview.js",
  format: "iife",
  platform: "browser",
  sourcemap: true,
  minify: !watch,
};

if (watch) {
  // watch は常駐プロセス(context API)が必要なので、こちらでのみ使う。
  const extensionCtx = await esbuild.context(extensionOptions);
  const webviewCtx = await esbuild.context(webviewOptions);
  await extensionCtx.watch();
  await webviewCtx.watch();
  console.log("watching...");
} else {
  // 1回限りのビルドは、常駐プロセスを作らない build() を使う
  // (環境によっては context() が固まることがあったため)。
  await esbuild.build(extensionOptions);
  await esbuild.build(webviewOptions);
}
