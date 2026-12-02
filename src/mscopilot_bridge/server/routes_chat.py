from __future__ import annotations

import contextlib
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from ..core.code_extract import append_edit_suffix, has_leading_code_fence, strip_leading_code_fence
from ..core.errors import DriverOperationError, InputTooLongError, LoginRequiredError, QueueTimeoutError
from ..core.models import Message, SendPlan
from .schemas import ChatRequest, ChatResponseChunk, ChatResponseMessage, GenerateRequest, GenerateResponse

logger = logging.getLogger(__name__)
request_logger = logging.getLogger("mscopilot_bridge.request")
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
    """MS Copilot側の会話がまだ無ければ開始し、増えた分を順に返す。

    「新規会話を開くか」(MS Copilot側の実際の会話リセット)と「差分送信か
    履歴をまとめ直すか」(プロンプトの組み方)は別の判断にしている。
    後者はConversationManagerの継続判定(plan.new_conversation)のまま。
    前者はapp.state.conversation_startedで管理し、/bridge/reset(New Chat
    ボタン)が押されるまでは一度開いた会話を使い続ける(編集系の
    /api/generate呼び出しを挟んでも、MS Copilot側に新しい会話が
    どんどん作られないようにするため)。

    クライアントの切断・キャンセルなど異常終了時は、MS Copilot画面の
    「停止」ボタンを押して生成を止めてから例外を伝播する。

    リクエストごとにIDを振り、送信方式(差分/新規)・文字数・所要時間・
    結果をJSON形式で標準出力に出す。プロンプトと回答の本文は
    LOG_LEVEL=DEBUG のときだけ出す(個人のコードがログに残らないように)。
    """
    driver = request.app.state.driver
    conversation = request.app.state.conversation

    request_id = uuid.uuid4().hex[:12]
    send_mode = "diff" if not plan.new_conversation else "new"
    started_at = time.monotonic()

    if not request.app.state.conversation_started:
        await driver.new_conversation()
        request.app.state.conversation_started = True

    full_text = ""
    try:
        async for chunk in driver.send(plan.text_to_send):
            full_text += chunk
            yield chunk
    except BaseException as exc:
        with contextlib.suppress(Exception):
            await driver.stop_generation()
        _log_request(request_id, send_mode, plan.text_to_send, None, started_at, error=exc)
        raise

    conversation.commit(messages, full_text)
    request.app.state.last_success_at = _now()
    _log_request(request_id, send_mode, plan.text_to_send, full_text, started_at, error=None)


async def _drive_isolated_generation(request: Request, prompt: str) -> AsyncIterator[str]:
    """会話履歴(ConversationManager)のコミット対象には入れず送る。

    /api/generate は Continue の「編集」機能や、専用拡張の各編集系コマンドが
    使う、補完(completion)型のリクエストを想定している。プロンプトは
    既に完成した形で渡ってくるため PromptBuilder は使わず、そのまま送る。
    チャットの履歴にこの内容はコミットしない(次のチャットの差分送信判定を
    壊さないため)が、MS Copilot側の会話自体は /bridge/reset が押されるまで
    使い回す(編集系の呼び出しのたびにMS Copilot側へ新しい会話が
    どんどん作られてしまうのを避けるため)。
    """
    driver = request.app.state.driver

    request_id = uuid.uuid4().hex[:12]
    started_at = time.monotonic()
    send_mode = "new"

    if not request.app.state.conversation_started:
        await driver.new_conversation()
        request.app.state.conversation_started = True
    else:
        send_mode = "reuse"

    full_text = ""
    try:
        async for chunk in driver.send(prompt):
            full_text += chunk
            yield chunk
    except BaseException as exc:
        with contextlib.suppress(Exception):
            await driver.stop_generation()
        _log_request(request_id, send_mode, prompt, None, started_at, error=exc)
        raise

    request.app.state.last_success_at = _now()
    _log_request(request_id, send_mode, prompt, full_text, started_at, error=None)


def _log_request(
    request_id: str,
    send_mode: str,
    prompt: str,
    reply: str | None,
    started_at: float,
    *,
    error: BaseException | None,
) -> None:
    record = {
        "request_id": request_id,
        "send_mode": send_mode,
        "char_count": len(prompt),
        "duration_s": round(time.monotonic() - started_at, 3),
        "result": "error" if error is not None else "ok",
    }
    if error is not None:
        record["error"] = str(error)
    request_logger.info(json.dumps(record, ensure_ascii=False))

    if request_logger.isEnabledFor(logging.DEBUG):
        debug_record: dict[str, str] = {"request_id": request_id, "prompt": prompt}
        if reply is not None:
            debug_record["reply"] = reply
        request_logger.debug(json.dumps(debug_record, ensure_ascii=False))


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
    if len(body.prompt) > settings.max_input_chars:
        raise HTTPException(
            status_code=400, detail=f"input exceeds MAX_INPUT_CHARS={settings.max_input_chars}"
        )

    prompt_to_send = (
        append_edit_suffix(body.prompt, settings.edit_suffix_prompt)
        if settings.extract_code_for_edit
        else body.prompt
    )

    queue = request.app.state.queue
    full_text = ""
    try:
        async with queue.acquire():
            async for chunk in _drive_isolated_generation(request, prompt_to_send):
                full_text += chunk
    except QueueTimeoutError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LoginRequiredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DriverOperationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if settings.extract_code_for_edit:
        if not has_leading_code_fence(full_text):
            # コードブロックとして返ってこなかった場合、そのまま返すと
            # 説明文がコードとして適用され、ファイルを壊してしまう。
            # 壊すよりは明示的にエラーにする。
            raise HTTPException(
                status_code=500,
                detail="MS Copilotの回答にコードブロックが含まれていませんでした。もう一度試すか、チャットで確認してください。",
            )
        response_text = strip_leading_code_fence(full_text)
    else:
        response_text = full_text

    body_json = GenerateResponse(
        model=settings.model_name,
        created_at=_now(),
        response=response_text,
        done=True,
        done_reason="stop",
        eval_count=len(full_text),
    ).model_dump_json()

    # Ollama本来の /api/generate は stream:false でも、末尾に改行の付いた
    # NDJSON1行として返す。Continueはstreamの値に関わらずレスポンスを
    # 改行区切りとして読むため、改行の無い普通のJSONオブジェクトを返すと
    # 「1行」として認識されず、何も取り出せなかった(編集結果が空になる)。
    return StreamingResponse(iter([body_json + "\n"]), media_type="application/x-ndjson")
