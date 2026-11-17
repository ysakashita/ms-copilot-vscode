from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

from .errors import QueueTimeoutError


class RequestQueue:
    """リクエストを1件ずつ処理する(asyncio.Lock + 待ちタイムアウト)。

    第1版は複数ユーザー・同時実行を対象外とするため、待ち行列の深さは
    管理せず、ロックが取れているかどうかだけを queue_length として扱う。
    """

    def __init__(self, timeout_s: float) -> None:
        self._lock = asyncio.Lock()
        self._timeout_s = timeout_s

    @property
    def length(self) -> int:
        return 1 if self._lock.locked() else 0

    @contextlib.asynccontextmanager
    async def acquire(self) -> AsyncIterator[None]:
        try:
            await asyncio.wait_for(self._lock.acquire(), timeout=self._timeout_s)
        except TimeoutError as exc:
            raise QueueTimeoutError("processing of a previous request is still running") from exc
        try:
            yield
        finally:
            self._lock.release()
