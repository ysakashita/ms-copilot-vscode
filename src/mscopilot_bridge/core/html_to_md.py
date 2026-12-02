from __future__ import annotations

import re

from bs4 import BeautifulSoup, NavigableString, Tag

_LANG_CLASS_RE = re.compile(r"(?:language|lang)-([\w+-]+)")
_HEADING_NAMES = {f"h{i}" for i in range(1, 7)}


#: MS Copilot Web(M365 Copilot UI)のコードブロックは <pre><code> ではなく、
#: 独自の仮想化コードエディタになっている。
#: 言語名は [data-testid="one-copilot-code-identity"] の中のテキスト、
#: 各行は [data-line-index] を持つ要素に入っている。
_MSCOPILOT_CODE_BLOCK_CLASS = "scriptor-component-code-block"
_MSCOPILOT_LANG_DISPLAY_TO_FENCE = {"plain text": ""}


def html_to_markdown(html: str) -> str:
    """回答欄のHTMLをMarkdownに変換する。

    通常のテキストは <p> <ul> <code> などの一般的なタグで来るが、コード
    ブロック(```言語名で囲む部分)だけは MS Copilot独自の仮想化コードエディタ
    構造(_render_mscopilot_code_block参照)になっているため、別扱いする。
    <pre><code class="language-xx"> 形式(単体テスト用の簡易HTML等)にも
    念のため対応する。
    """
    soup = BeautifulSoup(html, "html.parser")
    return _render_children(soup).strip() + "\n"


def _render_children(node) -> str:
    return "".join(_render_node(child) for child in node.children)


def _render_node(node) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""

    name = node.name.lower()

    if name in ("script", "style"):
        return ""
    if name == "br":
        return "\n"
    if name == "div" and _MSCOPILOT_CODE_BLOCK_CLASS in (node.get("class") or []):
        return _render_mscopilot_code_block(node)
    if name in ("p", "div"):
        return _render_children(node).strip() + "\n\n"
    if name in ("strong", "b"):
        return f"**{_render_children(node).strip()}**"
    if name in ("em", "i"):
        return f"*{_render_children(node).strip()}*"
    if name == "a":
        href = node.get("href", "")
        return f"[{_render_children(node).strip()}]({href})"
    if name == "code" and (node.parent is None or node.parent.name != "pre"):
        return f"`{node.get_text()}`"
    if name == "pre":
        return _render_pre(node)
    if name in ("ul", "ol"):
        return _render_list(node, ordered=name == "ol")
    if name in _HEADING_NAMES:
        level = int(name[1])
        return "#" * level + " " + _render_children(node).strip() + "\n\n"

    return _render_children(node)


def _render_pre(node: Tag) -> str:
    code = node.find("code")
    lang = ""
    if code is not None:
        for cls in code.get("class", []):
            match = _LANG_CLASS_RE.match(cls)
            if match:
                lang = match.group(1)
                break
        text = code.get_text()
    else:
        text = node.get_text()
    text = _normalize_code_whitespace(text.rstrip("\n"))
    return _fence_block(lang, text)


def _render_mscopilot_code_block(node: Tag) -> str:
    lang_el = node.select_one('[data-testid="one-copilot-code-identity"] span')
    lang = _normalize_mscopilot_lang(lang_el.get_text()) if lang_el is not None else ""

    line_divs = node.select("[data-line-index]")
    text = "\n".join(div.get_text() for div in line_divs)
    return _fence_block(lang, _normalize_code_whitespace(text))


def _normalize_code_whitespace(text: str) -> str:
    # MS Copilotの仮想化コードエディタは、インデントの保持に半角スペースの
    # 代わりにU+00A0(NBSP)を使うことがある。そのままだとPython側で
    # IndentationError・不可視文字エラーの原因になるため、通常の半角
    # スペースに正規化する。
    return text.replace(" ", " ")


def _fence_block(lang: str, text: str) -> str:
    # text が空のとき f"```{lang}\n{text}\n```" のように書くと
    # "```lang\n\n```" になり、中に \n\n (空行)ができてしまう。
    # これはストリーミング中の差分検出で「ブロックの区切り」と誤認され、
    # 生成中(言語名がまだ全部表示されていない段階)のコードブロックが
    # 中途半端な内容で確定してしまう原因になるため、空のときは \n\n を
    # 作らない形にする。
    body = f"```{lang}\n{text}\n```" if text else f"```{lang}\n```"
    return body + "\n\n"


def _normalize_mscopilot_lang(display_name: str) -> str:
    key = display_name.strip().lower()
    if key in _MSCOPILOT_LANG_DISPLAY_TO_FENCE:
        return _MSCOPILOT_LANG_DISPLAY_TO_FENCE[key]
    return key.replace(" ", "")


def _render_list(node: Tag, *, ordered: bool) -> str:
    items = []
    for i, li in enumerate(node.find_all("li", recursive=False), start=1):
        prefix = f"{i}. " if ordered else "- "
        items.append(prefix + _render_children(li).strip())
    return "\n".join(items) + "\n\n"
