from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(case_sensitive=False)

    # m365.cloud.microsoft は組織(会社等)のMicrosoftアカウントでの
    # Copilotの接続先。config/selectors.yaml のセレクタは個人向けの
    # copilot.microsoft.com で確認したものなので、UI構造が違う場合は
    # 再調査が必要(scripts/spike_explore.py 参照)。
    copilot_url: str = Field(default="https://m365.cloud.microsoft/chat", alias="COPILOT_URL")
    profile_dir: Path = Field(default=Path("/data/profile"), alias="PROFILE_DIR")
    # 初回ログイン・CAPTCHA対応用。chrome://inspect から接続する
    # (VNCは使わない方針。127.0.0.1のみに公開すること)。
    cdp_port: int = Field(default=9222, alias="CDP_PORT")
    model_name: str = Field(default="copilot", alias="MODEL_NAME")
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
