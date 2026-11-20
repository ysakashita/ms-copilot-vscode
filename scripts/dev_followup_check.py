"""Step5(差分送信)の動作確認用の使い捨てスクリプト。

サーバー(uvicorn)を先に起動しておくこと:
    PROFILE_DIR=.spike-profile uv run uvicorn mscopilot_bridge.server.app:app --port 11434

実行:
    uv run python scripts/dev_followup_check.py

1回目の回答をそのまま(改変せず)2回目のリクエストの assistant メッセージに
使うことで、手動コピペによる文字列のズレを防ぐ。
"""

from __future__ import annotations

import httpx

API_BASE = "http://127.0.0.1:11434"


def chat(messages: list[dict]) -> dict:
    resp = httpx.post(
        f"{API_BASE}/api/chat",
        json={"model": "mscopilot", "messages": messages, "stream": False},
        timeout=200,
    )
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    q1 = "好きな食べ物を3つ教えて"
    print(f"[1回目] {q1}")
    result1 = chat([{"role": "user", "content": q1}])
    reply1 = result1["message"]["content"]
    print(reply1)
    print("-" * 40)

    q2 = "その中で1番最初に挙げたものについて、もう少し詳しく教えて"
    print(f"[2回目] {q2}")
    result2 = chat(
        [
            {"role": "user", "content": q1},
            {"role": "assistant", "content": reply1},
            {"role": "user", "content": q2},
        ]
    )
    print(result2["message"]["content"])


if __name__ == "__main__":
    main()
