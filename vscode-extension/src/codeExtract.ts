// 回答からコードブロックを取り出す
const CODE_BLOCK_RE = /```[\w+-]*\n([\s\S]*?)```/g;

export function extractCodeBlocks(markdown: string): string[] {
  return [...markdown.matchAll(CODE_BLOCK_RE)].map((m) => m[1]);
}

export function extractFirstCodeBlock(markdown: string): string | null {
  const blocks = extractCodeBlocks(markdown);
  return blocks.length > 0 ? blocks[0] : null;
}

/**
 * /api/generate の編集用レスポンスから中身を取り出す。
 *
 * サーバー側(EXTRACT_CODE_FOR_EDIT)は回答の先頭の開始フェンス行だけを
 * 取り除いて返すため、"response" は末尾だけフェンスが残った形
 * ("コード\n```\n") になっている。末尾のフェンスを取り除いた上で、
 * まだ ``` が残っている(複数ブロック・説明文混在)場合や、そもそも
 * 末尾フェンスが見つからない場合は null を返す(= 差分表示を諦める)。
 */
export function extractEditedCode(response: string): string | null {
  const match = response.match(/^([\s\S]*?)\n?```\s*$/);
  if (!match) {
    return null;
  }
  const code = match[1];
  if (code.includes("```")) {
    return null;
  }
  return code;
}
