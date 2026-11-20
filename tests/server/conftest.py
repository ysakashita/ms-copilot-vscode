from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from mscopilot_bridge.core.models import DriverStatus
from mscopilot_bridge.server.app import create_app
from mscopilot_bridge.settings import Settings


class FakeMSCopilotDriver:
    """ブラウザなしでサーバー層をテストするための偽物ドライバー。

    MSCopilotDriver と同じインターフェース(start/stop/status/new_conversation/
    send/stop_generation)だけを満たす。
    """

    def __init__(
        self,
        *,
        chunks: list[str] | None = None,
        status: DriverStatus = DriverStatus.READY,
    ) -> None:
        self.chunks = chunks if chunks is not None else ["テスト", "応答", "です"]
        self._status = status
        self.sent_prompts: list[str] = []
        self.new_conversation_calls = 0
        self.stop_generation_calls = 0

    @property
    def reply(self) -> str:
        return "".join(self.chunks)

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def status(self) -> DriverStatus:
        return self._status

    async def new_conversation(self) -> None:
        self.new_conversation_calls += 1

    async def send(self, prompt: str) -> AsyncIterator[str]:
        self.sent_prompts.append(prompt)
        for chunk in self.chunks:
            yield chunk

    async def stop_generation(self) -> None:
        self.stop_generation_calls += 1


@pytest.fixture
def fake_driver() -> FakeMSCopilotDriver:
    return FakeMSCopilotDriver()


@pytest.fixture
async def client(fake_driver: FakeMSCopilotDriver) -> AsyncIterator[AsyncClient]:
    settings = Settings(max_input_chars=10_000)
    app = create_app(settings=settings, driver=fake_driver)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
