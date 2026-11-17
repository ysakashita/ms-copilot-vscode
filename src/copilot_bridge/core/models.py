from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal

Role = Literal["system", "user", "assistant"]


class DriverStatus(str, Enum):
    READY = "READY"
    BUSY = "BUSY"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class SendPlan:
    """ConversationManager.plan() の結果。新しい会話が必要かと、送るテキスト。"""

    new_conversation: bool
    text_to_send: str
