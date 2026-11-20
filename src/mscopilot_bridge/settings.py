from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_profile_dir() -> Path:
    return Path.home() / ".spike-profile"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(case_sensitive=False)

    # m365.cloud.microsoft は組織(会社等)のMicrosoftアカウントでの
    # MS Copilotの接続先。config/selectors.yaml のセレクタは個人向けの
    # copilot.microsoft.com で確認したものなので、UI構造が違う場合は
    # 再調査が必要(scripts/spike_explore.py 参照)。
    mscopilot_url: str = Field(default="https://m365.cloud.microsoft/chat", alias="MSCOPILOT_URL")
    # 既定では $HOME/.spike-profile を使う。別アカウント等で切り替えたい
    # ときだけ PROFILE_DIR 環境変数で明示的に指定する。
    profile_dir: Path = Field(default_factory=_default_profile_dir, alias="PROFILE_DIR")
    model_name: str = Field(default="mscopilot", alias="MODEL_NAME")
    context_length: int = Field(default=32000, alias="CONTEXT_LENGTH")
    max_input_chars: int = Field(default=10000, alias="MAX_INPUT_CHARS")
    poll_interval_ms: int = Field(default=300, alias="POLL_INTERVAL_MS")
    stable_ms: int = Field(default=1500, alias="STABLE_MS")
    response_timeout_s: int = Field(default=180, alias="RESPONSE_TIMEOUT_S")
    queue_timeout_s: int = Field(default=300, alias="QUEUE_TIMEOUT_S")
    min_interval_s: int = Field(default=3, alias="MIN_INTERVAL_S")
    extract_code_for_edit: bool = Field(default=True, alias="EXTRACT_CODE_FOR_EDIT")
    edit_suffix_prompt: str = Field(
        default="回答はコードブロック1つだけで返し、説明や前置きは書かないでください。",
        alias="EDIT_SUFFIX_PROMPT",
    )
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")


def get_settings() -> Settings:
    return Settings()
