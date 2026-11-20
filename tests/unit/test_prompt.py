import pytest

from mscopilot_bridge.core.errors import InputTooLongError
from mscopilot_bridge.core.models import Message
from mscopilot_bridge.core.prompt import PromptBuilder


def test_build_includes_all_messages():
    builder = PromptBuilder(max_input_chars=10_000)
    messages = [
        Message(role="system", content="日本語で答えて"),
        Message(role="user", content="質問1"),
        Message(role="assistant", content="回答1"),
        Message(role="user", content="質問2"),
    ]
    text = builder.build(messages)
    assert text == (
        "[System]\n日本語で答えて\n\n"
        "[User]\n質問1\n\n"
        "[Assistant]\n回答1\n\n"
        "[User]\n質問2"
    )


def test_build_drops_oldest_history_when_over_limit():
    builder = PromptBuilder(max_input_chars=40)
    messages = [
        Message(role="system", content="S"),
        Message(role="user", content="古い質問" * 5),
        Message(role="assistant", content="古い回答" * 5),
        Message(role="user", content="最新"),
    ]
    text = builder.build(messages)
    assert "古い質問" not in text
    assert "最新" in text
    assert "S" in text


def test_build_raises_when_still_over_limit_without_history():
    builder = PromptBuilder(max_input_chars=5)
    messages = [Message(role="user", content="とても長い質問文です")]
    with pytest.raises(InputTooLongError):
        builder.build(messages)


def test_build_requires_last_message_from_user():
    builder = PromptBuilder(max_input_chars=1000)
    messages = [Message(role="assistant", content="x")]
    with pytest.raises(ValueError):
        builder.build(messages)
