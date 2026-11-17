from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Selectors:
    """画面要素のセレクタ。config/selectors.yaml から読み込む。"""

    input: str
    send_button: str
    stop_button: str
    answer: str
    new_chat_button: str
    login_indicator: str

    @classmethod
    def from_yaml(cls, path: Path | str) -> "Selectors":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(
            input=data["input"],
            send_button=data["send_button"],
            stop_button=data["stop_button"],
            answer=data["answer"],
            new_chat_button=data["new_chat_button"],
            login_indicator=data["login_indicator"],
        )
