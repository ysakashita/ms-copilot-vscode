from __future__ import annotations

from .errors import InputTooLongError
from .models import Message

_LABELS = {"system": "System", "user": "User", "assistant": "Assistant"}


class PromptBuilder:
    """複数メッセージを1つのテキストにまとめ、文字数上限に合わせて古い履歴を削る。"""

    def __init__(self, max_input_chars: int) -> None:
        self._max_input_chars = max_input_chars

    def build(self, messages: list[Message]) -> str:
        if not messages:
            raise ValueError("messages must not be empty")

        system = [m for m in messages if m.role == "system"]
        rest = [m for m in messages if m.role != "system"]
        if not rest or rest[-1].role != "user":
            raise ValueError("last message must be from user")

        latest_user = rest[-1]
        history = rest[:-1]

        while True:
            text = self._render(system, history, latest_user)
            if len(text) <= self._max_input_chars:
                return text
            if not history:
                raise InputTooLongError(
                    f"input exceeds MAX_INPUT_CHARS={self._max_input_chars}"
                )
            history = history[1:]

    @staticmethod
    def _render(system: list[Message], history: list[Message], latest_user: Message) -> str:
        blocks = [f"[{_LABELS[m.role]}]\n{m.content}" for m in system]
        blocks += [f"[{_LABELS[m.role]}]\n{m.content}" for m in history]
        blocks.append(f"[{_LABELS[latest_user.role]}]\n{latest_user.content}")
        return "\n\n".join(blocks)
