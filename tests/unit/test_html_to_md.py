from mscopilot_bridge.core.html_to_md import html_to_markdown


def test_paragraph_and_bold():
    html = "<p>Hello <strong>world</strong></p>"
    assert html_to_markdown(html) == "Hello **world**\n"


def test_code_block_with_language():
    html = '<pre><code class="language-python">print(1)</code></pre>'
    assert html_to_markdown(html) == "```python\nprint(1)\n```\n"


def test_code_block_normalizes_nbsp_indentation():
    html = '<pre><code class="language-python">if True:\n    pass</code></pre>'
    assert html_to_markdown(html) == "```python\nif True:\n    pass\n```\n"


def test_mscopilot_virtualized_code_block_normalizes_nbsp_indentation():
    html = (
        '<div class="scriptor-component-code-block">'
        '<div data-testid="one-copilot-code-identity"><span>Python</span></div>'
        '<div data-line-index="0">if True:</div>'
        '<div data-line-index="1">    pass</div>'
        "</div>"
    )
    assert html_to_markdown(html) == "```python\nif True:\n    pass\n```\n"


def test_inline_code():
    html = "<p>run <code>ls -la</code> here</p>"
    assert html_to_markdown(html) == "run `ls -la` here\n"


def test_unordered_list():
    html = "<ul><li>a</li><li>b</li></ul>"
    assert html_to_markdown(html) == "- a\n- b\n"


def test_ordered_list():
    html = "<ol><li>a</li><li>b</li></ol>"
    assert html_to_markdown(html) == "1. a\n2. b\n"


def test_link():
    html = '<p>see <a href="https://example.com">here</a></p>'
    assert html_to_markdown(html) == "see [here](https://example.com)\n"


def test_multiple_paragraphs():
    html = "<p>first</p><p>second</p>"
    assert html_to_markdown(html) == "first\n\nsecond\n"
