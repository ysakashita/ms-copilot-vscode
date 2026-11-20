from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model: str
    messages: list[ChatMessage]
    stream: bool = True
    options: dict | None = None
    format: str | None = None
    keep_alive: str | int | None = None
    tools: list[dict] | None = None
    images: list[str] | None = None


class ChatResponseMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class ChatResponseChunk(BaseModel):
    model: str
    created_at: str
    message: ChatResponseMessage
    done: bool
    done_reason: str | None = None
    total_duration: int | None = None
    load_duration: int | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration: int | None = None
    eval_count: int | None = None
    eval_duration: int | None = None


class GenerateRequest(BaseModel):
    model: str
    prompt: str
    stream: bool = False
    options: dict | None = None


class GenerateResponse(BaseModel):
    model: str
    created_at: str
    response: str
    done: bool = True
    done_reason: str | None = None
    total_duration: int | None = None
    eval_count: int | None = None
    eval_duration: int | None = None


class ShowRequest(BaseModel):
    # Ollamaクライアントによっては "model" ではなく "name" を使うため、
    # どちらでも受け取れるようにする(422対策)。
    model: str | None = None
    name: str | None = None

    @property
    def model_or_name(self) -> str | None:
        return self.model or self.name


class ModelDetails(BaseModel):
    family: str = "mscopilot"
    parameter_size: str = "unknown"
    quantization_level: str = "none"


class ShowResponse(BaseModel):
    modelfile: str = ""
    parameters: str = ""
    template: str = ""
    details: ModelDetails = Field(default_factory=ModelDetails)
    model_info: dict
    capabilities: list[str] = Field(default_factory=lambda: ["completion"])


class TagModel(BaseModel):
    name: str
    model: str
    modified_at: str
    size: int = 0
    digest: str = "mscopilot"
    details: ModelDetails = Field(default_factory=ModelDetails)


class TagsResponse(BaseModel):
    models: list[TagModel]


class VersionResponse(BaseModel):
    version: str = "0.6.0"


class HealthResponse(BaseModel):
    status: Literal["READY", "BUSY", "LOGIN_REQUIRED", "ERROR"]
    last_success_at: str | None
    queue_length: int


class ErrorResponse(BaseModel):
    error: str
