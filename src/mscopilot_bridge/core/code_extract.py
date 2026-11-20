from __future__ import annotations

import re

_LEADING_FENCE_RE = re.compile(r"^```[\w+-]*[ \t]*\r?\n")


def strip_leading_code_fence(text: str) -> str:
    """先頭が ```言語名 のコードフェンス開始行なら、その1行だけを取り除く。

    Continueの補完(completion)型の編集テンプレートは、プロンプト側で
    既に開始フェンスまで用意しておき、モデルの出力はその続き(コード本体+
    終了フェンス)だけを返すことを期待する。MS Copilotは独立した完全な回答
    (開始・終了フェンス付き)を返してくるため、ここで開始フェンス行だけ
    落として辻褄を合わせる(/api/generate の編集リクエスト対応)。
    """
    match = _LEADING_FENCE_RE.match(text)
    if not match:
        return text
    return text[match.end() :]


def has_leading_code_fence(text: str) -> bool:
    """先頭が ```言語名 のコードフェンス開始行かどうか。"""
    return _LEADING_FENCE_RE.match(text) is not None


def append_edit_suffix(prompt: str, suffix: str) -> str:
    """編集指示の末尾に「コードブロック1つだけで答えて」という指示を加える。

    Continueの補完型テンプレートは `<|im_end|>` でユーザー発言を区切り、
    その後にアシスタントの(途中までの)発言が続く。指示はユーザー発言側に
    入れる必要があるため、最初の `<|im_end|>` の直前に挿入する。見つからな
    ければ(通常のプロンプトなど)末尾にそのまま追加する。
    """
    if not suffix:
        return prompt
    marker = "<|im_end|>"
    idx = prompt.find(marker)
    if idx == -1:
        return prompt.rstrip("\n") + "\n\n" + suffix
    return prompt[:idx] + "\n" + suffix + prompt[idx:]
