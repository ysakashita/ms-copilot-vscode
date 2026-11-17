// 回答からコードブロックを取り出す
const CODE_BLOCK_RE = /```[\w+-]*\n([\s\S]*?)```/g;

export function extractCodeBlocks(markdown: string): string[] {
  return [...markdown.matchAll(CODE_BLOCK_RE)].map((m) => m[1]);
}

export function extractFirstCodeBlock(markdown: string): string | null {
  const blocks = extractCodeBlocks(markdown);
  return blocks.length > 0 ? blocks[0] : null;
}
