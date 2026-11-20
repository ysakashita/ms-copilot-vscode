from __future__ import annotations

import argparse
import asyncio

from .core.driver import MSCopilotDriver
from .core.reader import ResponseReader
from .core.selectors import Selectors
from .settings import get_settings


async def _main(question: str) -> None:
    settings = get_settings()
    selectors = Selectors.from_yaml("config/selectors.yaml")
    reader = ResponseReader(
        poll_interval_ms=settings.poll_interval_ms,
        stable_ms=settings.stable_ms,
        response_timeout_s=settings.response_timeout_s,
    )
    driver = MSCopilotDriver(
        mscopilot_url=settings.mscopilot_url,
        profile_dir=str(settings.profile_dir),
        selectors=selectors,
        reader=reader,
        min_interval_s=settings.min_interval_s,
    )
    await driver.start()
    try:
        async for chunk in driver.send(question):
            print(chunk, end="", flush=True)
        print()
    finally:
        await driver.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="MS Copilot Bridge の動作確認用CLI")
    parser.add_argument("question", help="MS Copilotに送る質問文")
    args = parser.parse_args()
    asyncio.run(_main(args.question))


if __name__ == "__main__":
    main()
