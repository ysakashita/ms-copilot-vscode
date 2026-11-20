from __future__ import annotations


class BridgeError(Exception):
    """mscopilot_bridge.core の例外の基底クラス。"""


class UnsupportedInputError(BridgeError):
    """images など、第1版で対応していない入力項目が指定された。"""


class InputTooLongError(BridgeError):
    """履歴を削ってもなお MAX_INPUT_CHARS を超える。"""


class LoginRequiredError(BridgeError):
    """ログイン切れ・CAPTCHA対応が必要で、人の操作(noVNC)が要る。"""


class QueueTimeoutError(BridgeError):
    """前のリクエストの完了待ちが QUEUE_TIMEOUT_S を超えた。"""


class DriverOperationError(BridgeError):
    """画面操作(送信・停止・新規会話など)が失敗した。"""

    def __init__(self, operation: str, *, cause: Exception | None = None) -> None:
        super().__init__(f"operation failed: {operation}")
        self.operation = operation
        self.cause = cause
