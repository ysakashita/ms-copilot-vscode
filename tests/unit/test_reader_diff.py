"""ResponseReader の差分ロジック(_confirmed_prefix / _advance / _flush_remaining)の単体テスト。

実際のPlaywright Locatorは使わず、HTML→Markdown変換の結果だけを検証する。
"""

from __future__ import annotations

from mscopilot_bridge.core.reader import ResponseReader, _confirmed_prefix


def test_confirmed_prefix_empty_when_single_line():
    assert _confirmed_prefix("Hello world\n") == ""


def test_confirmed_prefix_up_to_last_completed_block():
    markdown = "Hello world\n\nSecond pa\n"
    assert _confirmed_prefix(markdown) == "Hello world\n\n"


def test_advance_yields_nothing_while_single_paragraph_grows():
    new_part, sent = ResponseReader._advance("<p>Hello wor", "")
    assert new_part == ""
    assert sent == ""

    new_part, sent = ResponseReader._advance("<p>Hello world</p>", sent)
    assert new_part == ""
    assert sent == ""


def test_advance_confirms_previous_paragraph_once_next_one_starts():
    new_part, sent = ResponseReader._advance("<p>Hello world</p><p>Second pa", "")
    assert new_part == "Hello world\n\n"
    assert sent == "Hello world\n\n"


async def test_flush_remaining_completes_the_final_paragraph():
    sent = "Hello world\n\n"
    final_html = "<p>Hello world</p><p>Second paragraph</p>"

    remainder = "".join([chunk async for chunk in ResponseReader._flush_remaining(final_html, sent)])
    assert remainder == "Second paragraph\n"
    assert sent + remainder == "Hello world\n\nSecond paragraph\n"


async def test_streaming_sequence_reconstructs_full_text():
    """ポーリングの各時点のHTMLを順に与え、最終的に全文が再構成できることを確認する。"""
    sent = ""
    collected = ""

    for html in ("<p>Hello wor", "<p>Hello world</p>", "<p>Hello world</p><p>Second pa"):
        new_part, sent = ResponseReader._advance(html, sent)
        collected += new_part

    final_html = "<p>Hello world</p><p>Second paragraph</p>"
    async for chunk in ResponseReader._flush_remaining(final_html, sent):
        collected += chunk

    assert collected == "Hello world\n\nSecond paragraph\n"


def _mscopilot_code_block_html(lang: str, lines: list[str]) -> str:
    line_divs = "".join(f'<div data-line-index="{i}">{line}</div>' for i, line in enumerate(lines))
    return (
        '<div class="scriptor-component-code-block">'
        f'<div data-testid="one-copilot-code-identity"><span>{lang}</span></div>'
        f"<div>{line_divs}</div>"
        "</div>"
    )


async def test_streaming_code_block_is_not_split_mid_formation():
    """実際に発生した不具合の再現:コードブロックが唯一の内容のとき、
    言語名や中身が表示し終わる前に千切れた状態で確定しないこと。"""
    sent = ""
    collected = ""

    for html in (
        _mscopilot_code_block_html("", []),
        _mscopilot_code_block_html("p", []),
        _mscopilot_code_block_html("py", []),
        _mscopilot_code_block_html("python", []),
        _mscopilot_code_block_html("python", ['print "こんにちは、世界！"']),
    ):
        new_part, sent = ResponseReader._advance(html, sent)
        # 唯一のブロックが完成するまでは何も確定しないはず
        assert new_part == ""

    final_html = _mscopilot_code_block_html("python", ['print "こんにちは、世界！"'])
    async for chunk in ResponseReader._flush_remaining(final_html, sent):
        collected += chunk

    assert collected == '```python\nprint "こんにちは、世界！"\n```\n'
