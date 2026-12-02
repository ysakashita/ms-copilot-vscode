from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request

from .schemas import (
    HealthResponse,
    ModelDetails,
    ShowRequest,
    ShowResponse,
    TagModel,
    TagsResponse,
    VersionResponse,
)

router = APIRouter()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("/")
@router.head("/")
async def root() -> str:
    return "Ollama is running"


@router.get("/api/version", response_model=VersionResponse)
async def version() -> VersionResponse:
    return VersionResponse()


@router.get("/api/tags", response_model=TagsResponse)
async def tags(request: Request) -> TagsResponse:
    settings = request.app.state.settings
    return TagsResponse(
        models=[TagModel(name=settings.model_name, model=settings.model_name, modified_at=_now())]
    )


@router.post("/api/show", response_model=ShowResponse)
async def show(body: ShowRequest, request: Request) -> ShowResponse:
    settings = request.app.state.settings
    model_name = body.model_or_name
    if model_name != settings.model_name:
        raise HTTPException(status_code=404, detail=f'model "{model_name}" not found')
    return ShowResponse(
        model_info={"general.context_length": settings.context_length},
        details=ModelDetails(),
        capabilities=["completion"],
    )


@router.get("/healthz", response_model=HealthResponse)
async def healthz(request: Request) -> HealthResponse:
    driver = request.app.state.driver
    queue = request.app.state.queue
    status = await driver.status()
    return HealthResponse(
        status=status.value,
        last_success_at=request.app.state.last_success_at,
        queue_length=queue.length,
    )


@router.post("/bridge/reset")
async def bridge_reset(request: Request) -> dict:
    request.app.state.conversation.reset()
    # 次の送信(チャット・編集のどちらでも)でMS Copilot側に新しい会話を開く
    request.app.state.conversation_started = False
    return {"ok": True}
