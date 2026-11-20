from mscopilot_bridge.core.code_extract import (
    append_edit_suffix,
    has_leading_code_fence,
    strip_leading_code_fence,
)


def test_strips_leading_fence_with_language():
    reply = '```python\nprint "こんにちは、世界！"\n```\n'
    assert strip_leading_code_fence(reply) == 'print "こんにちは、世界！"\n```\n'


def test_strips_leading_fence_without_language():
    reply = "```\nhello\n```\n"
    assert strip_leading_code_fence(reply) == "hello\n```\n"


def test_leaves_text_without_leading_fence_unchanged():
    reply = "説明文です。\n\n```python\nprint(1)\n```\n"
    assert strip_leading_code_fence(reply) == reply


def test_empty_text_unchanged():
    assert strip_leading_code_fence("") == ""


def test_has_leading_code_fence():
    assert has_leading_code_fence("```python\nprint(1)\n```\n") is True
    assert has_leading_code_fence("説明文です\n```python\nprint(1)\n```\n") is False
    assert has_leading_code_fence("") is False


def test_append_edit_suffix_before_im_end_marker():
    prompt = "<|im_start|>user\ninstruction<|im_end|>\n<|im_start|>assistant\n"
    result = append_edit_suffix(prompt, "コードブロック1つだけで答えて")
    assert result == (
        "<|im_start|>user\ninstruction\nコードブロック1つだけで答えて"
        "<|im_end|>\n<|im_start|>assistant\n"
    )


def test_append_edit_suffix_falls_back_to_tail_when_no_marker():
    result = append_edit_suffix("普通の質問", "コードブロック1つだけで答えて")
    assert result == "普通の質問\n\nコードブロック1つだけで答えて"


def test_append_edit_suffix_noop_when_empty():
    assert append_edit_suffix("prompt", "") == "prompt"
