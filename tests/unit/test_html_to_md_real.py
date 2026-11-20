"""scripts/spike_explore.py で保存した実際のMS Copilot回答HTMLを使った検証。

answer セレクタ([data-testid="markdown-reply"])で切り出した部分を
html_to_markdown に通し、実際の構造(仮想化コードエディタなど)に対応
できているかを確認する。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from mscopilot_bridge.core.html_to_md import html_to_markdown

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def _load_answer_html(fixture_name: str) -> str:
    path = FIXTURES_DIR / fixture_name
    if not path.exists():
        pytest.skip(f"fixture not found: {path}")
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    replies = soup.select('[data-testid="markdown-reply"]')
    if not replies:
        pytest.skip(f"no markdown-reply found in: {path}")
    return str(replies[-1])


def test_python_fizzbuzz_code_block():
    html = _load_answer_html("spike_20261117T062057Z_done.html")
    markdown = html_to_markdown(html)

    assert "```python" in markdown
    assert 'for i in range(1, 101):' in markdown
    assert 'print("FizzBuzz")' in markdown
    # コードブロックの行が1行ずつ改行で区切られていること
    assert 'print("FizzBuzz")\n    elif i % 3 == 0:' in markdown


def test_go_fizzbuzz_plain_text_block_and_list():
    html = _load_answer_html("spike_20261117T062214Z_done.html")
    markdown = html_to_markdown(html)

    # 言語名が "Plain Text" のときはフェンスの言語を空にする
    assert "```\n" in markdown
    assert "FizzBuzz" in markdown
    assert "- " in markdown or "ポイント" in markdown
