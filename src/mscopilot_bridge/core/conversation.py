from __future__ import annotations

import hashlib

from .models import Message, SendPlan
from .prompt import PromptBuilder


class ConversationManager:
    """Ollamaの会話履歴とMS Copilotの会話の対応づけ。

    方式(b)「差分送信」を基本にし、合わないときは方式(a)「新規会話+履歴
    まとめ送信」に切り替える。

    前回送った履歴+前回の回答+新しいuserメッセージが、今回のリクエストの
    messagesと一致すれば、新しいuserメッセージだけを同じ会話に送る。
    一致しなければ(新しいチャット、編集、履歴の書き換えなど)、新しい
    会話を開き、PromptBuilderで履歴全体をまとめて送る。

    比較は各メッセージのハッシュで行う。assistantの回答はクライアント側で
    整形される可能性があるため、前後の空白を除いて比べる。
    """

    def __init__(self, prompt_builder: PromptBuilder) -> None:
        self._prompt_builder = prompt_builder
        self._expected_digests: list[str] | None = None

    def plan(self, messages: list[Message]) -> SendPlan:
        if not messages:
            raise ValueError("messages must not be empty")
        if messages[-1].role != "user":
            raise ValueError("last message must be from user")

        if self._is_continuation(messages):
            return SendPlan(new_conversation=False, text_to_send=messages[-1].content)

        text = self._prompt_builder.build(messages)
        return SendPlan(new_conversation=True, text_to_send=text)

    def commit(self, messages: list[Message], reply: str) -> None:
        prior = [*messages, Message(role="assistant", content=reply)]
        self._expected_digests = [_digest(m) for m in prior]

    def reset(self) -> None:
        self._expected_digests = None

    def _is_continuation(self, messages: list[Message]) -> bool:
        if self._expected_digests is None:
            return False
        prior = messages[:-1]
        if len(prior) != len(self._expected_digests):
            return False
        return [_digest(m) for m in prior] == self._expected_digests


def _digest(message: Message) -> str:
    normalized = message.content.strip()
    return hashlib.sha256(f"{message.role}\n{normalized}".encode("utf-8")).hexdigest()
