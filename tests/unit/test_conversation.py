from mscopilot_bridge.core.conversation import ConversationManager
from mscopilot_bridge.core.models import Message
from mscopilot_bridge.core.prompt import PromptBuilder


def _manager() -> ConversationManager:
    return ConversationManager(PromptBuilder(max_input_chars=10_000))


def test_first_turn_is_new_conversation():
    manager = _manager()
    plan = manager.plan([Message(role="user", content="質問1")])
    assert plan.new_conversation is True
    assert plan.text_to_send == "[User]\n質問1"


def test_matching_history_continues_conversation():
    manager = _manager()
    manager.commit([Message(role="user", content="質問1")], "回答1")

    plan = manager.plan(
        [
            Message(role="user", content="質問1"),
            Message(role="assistant", content="回答1"),
            Message(role="user", content="質問2"),
        ]
    )
    assert plan.new_conversation is False
    assert plan.text_to_send == "質問2"


def test_assistant_reply_whitespace_is_ignored():
    manager = _manager()
    manager.commit([Message(role="user", content="質問1")], "回答1")

    plan = manager.plan(
        [
            Message(role="user", content="質問1"),
            Message(role="assistant", content="  回答1  \n"),
            Message(role="user", content="質問2"),
        ]
    )
    assert plan.new_conversation is False


def test_mismatched_history_starts_new_conversation():
    manager = _manager()
    manager.commit([Message(role="user", content="質問1")], "回答1")

    plan = manager.plan([Message(role="user", content="全然違う質問")])
    assert plan.new_conversation is True
    assert plan.text_to_send == "[User]\n全然違う質問"


def test_reset_clears_continuation_state():
    manager = _manager()
    manager.commit([Message(role="user", content="質問1")], "回答1")
    manager.reset()

    plan = manager.plan(
        [
            Message(role="user", content="質問1"),
            Message(role="assistant", content="回答1"),
            Message(role="user", content="質問2"),
        ]
    )
    assert plan.new_conversation is True
