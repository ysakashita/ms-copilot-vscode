from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from ..core.errors import DriverOperationError, InputTooLongError, LoginRequiredError, QueueTimeoutError
from ..core.models import Message, SendPlan
from .schemas import ChatRequest, ChatResponseChunk, ChatResponseMessage, GenerateRequest, GenerateResponse

logger = logging.getLogger(__name__)
router = APIRouter()

_GENERATION_ERRORS = (QueueTimeoutError, LoginRequiredError, DriverOperationError)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate(request: Request, model: str, images: list[str] | None, tools: list[dict] | None) -> None:
    settings = request.app.state.settings
    if model != settings.model_name:
        raise HTTPException(status_code=404, detail=f'model "{model}" not found')
    if images:
        raise HTTPException(status_code=400, detail="images is not supported in v1")
    if tools:
        logger.warning("tools is not supported in v1; ignoring")


def _build_plan(request: Request, messages: list[Message]) -> SendPlan:
    conversation = request.app.state.conversation
    try:
        return conversation.plan(messages)
    except InputTooLongError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _drive_generation(
    request: Request, messages: list[Message], plan: SendPlan
) -> AsyncIterator[str]:
    """新規会話が必要なら開始し、Copilotに送って増えた分を順に返す。

    クライアントの切断・キャンセルなど異常終了時は、Copilot画面の
    「停止」ボタンを押して生成を止めてから例外を伝播する。
    """
    driver = request.app.state.driver
    conversation = request.app.state.conversation

    if plan.new_conversation:
        await driver.new_conversation()

    full_text = ""
    try:
        async for chunk in driver.send(plan.text_to_send):
            full_text += chunk
            yield chunk
    except BaseException:
        with contextlib.suppress(Exception):
            await driver.stop_generation()
        raise

    conversation.commit(messages, full_text)
    request.app.state.last_success_at = _now()


@router.post("/api/chat")
async def chat(chat_request: ChatRequest, request: Request):
    settings = request.app.state.settings
    _validate(request, chat_request.model, chat_request.images, chat_request.tools)
    messages = [Message(role=m.role, content=m.content) for m in chat_request.messages]
    plan = _build_plan(request, messages)

    if chat_request.stream:
        return StreamingResponse(
            _stream_generate(request, messages, plan), media_type="application/x-ndjson"
        )

    queue = request.app.state.queue
    full_text = ""
    try:
        async with queue.acquire():
            async for chunk in _drive_generation(request, messages, plan):
                full_text += chunk
    except QueueTimeoutError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LoginRequiredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DriverOperationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return ChatResponseChunk(
        model=settings.model_name,
        created_at=_now(),
        message=ChatResponseMessage(content=full_text),
        done=True,
        done_reason="stop",
        eval_count=len(full_text),
    )


async def _stream_generate(request: Request, messages: list[Message], plan: SendPlan):
    settings = request.app.state.settings
    queue = request.app.state.queue
    full_text = ""
    try:
        async with queue.acquire():
            async for chunk in _drive_generation(request, messages, plan):
                full_text += chunk
                yield ChatResponseChunk(
                    model=settings.model_name,
                    created_at=_now(),
                    message=ChatResponseMessage(content=chunk),
                    done=False,
                ).model_dump_json() + "\n"
    except _GENERATION_ERRORS as exc:
        yield json.dumps({"error": str(exc)}, ensure_ascii=False) + "\n"
        return

    yield ChatResponseChunk(
        model=settings.model_name,
        created_at=_now(),
        message=ChatResponseMessage(content=""),
        done=True,
        done_reason="stop",
        eval_count=len(full_text),
    ).model_dump_json() + "\n"


@router.post("/api/generate")
async def generate(body: GenerateRequest, request: Request):
    if body.stream:
        raise HTTPException(status_code=400, detail="streaming /api/generate is not supported in v1")

    settings = request.app.state.settings
    _validate(request, body.model, images=None, tools=None)
    messages = [Message(role="user", content=body.prompt)]
    plan = _build_plan(request, messages)

    queue = request.app.state.queue
    full_text = ""
    try:
        async with queue.acquire():
            async for chunk in _drive_generation(request, messages, plan):
                full_text += chunk
    except QueueTimeoutError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LoginRequiredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DriverOperationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return GenerateResponse(
        model=settings.model_name,
        created_at=_now(),
        response=full_text,
        done=True,
        done_reason="stop",
        eval_count=len(full_text),
    )
