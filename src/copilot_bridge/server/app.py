from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ..core.conversation import ConversationManager
from ..core.driver import CopilotDriver
from ..core.prompt import PromptBuilder
from ..core.queue import RequestQueue
from ..core.reader import ResponseReader
from ..core.selectors import Selectors
from ..settings import Settings, get_settings
from . import routes_chat, routes_meta


def create_app(*, settings: Settings | None = None, driver: CopilotDriver | None = None) -> FastAPI:
    """FastAPIアプリを組み立てる。

    テスト時は `driver` に偽物のドライバー(core層のインターフェースを満たす
    オブジェクト)を渡すと、ブラウザなしでサーバー層だけを検証できる。
    """
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)
    injected_driver = driver

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.last_success_at = None

        owns_driver = injected_driver is None
        app.state.driver = injected_driver or CopilotDriver(
            copilot_url=settings.copilot_url,
            profile_dir=str(settings.profile_dir),
            selectors=Selectors.from_yaml("config/selectors.yaml"),
            reader=ResponseReader(
                poll_interval_ms=settings.poll_interval_ms,
                stable_ms=settings.stable_ms,
                response_timeout_s=settings.response_timeout_s,
            ),
            min_interval_s=settings.min_interval_s,
            cdp_port=settings.cdp_port,
        )
        app.state.queue = RequestQueue(timeout_s=settings.queue_timeout_s)
        app.state.conversation = ConversationManager(
            PromptBuilder(max_input_chars=settings.max_input_chars)
        )

        if owns_driver:
            await app.state.driver.start()
        try:
            yield
        finally:
            if owns_driver:
                await app.state.driver.stop()

    app = FastAPI(title="Copilot Bridge", lifespan=lifespan)
    app.include_router(routes_meta.router)
    app.include_router(routes_chat.router)
    return app


app = create_app()
