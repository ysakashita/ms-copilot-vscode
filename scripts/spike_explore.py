"""Step1: Copilot Web の画面調査用スパイクスクリプト(使い捨て)。

このスクリプトは Claude では実行できません(Microsoftアカウントへの
ログインとCAPTCHA対応が必要なため)。手元の環境で実行してください。

CLI(cli.py)やサーバーはログイン判定を10秒ほどしか待たないため、
初回ログイン(特にパスワード入力に時間がかかる会社アカウントのEntra ID
認証)はこのスクリプトで先に済ませておくこと。そうしないと入力途中で
ブラウザが閉じられてしまう。

使い方:
    uv run --extra dev playwright install chromium   # 初回のみ
    uv run python scripts/spike_explore.py
    # 会社アカウント(m365.cloud.microsoft)を試す場合:
    COPILOT_URL=https://m365.cloud.microsoft/chat PROFILE_DIR=.work-profile \
      uv run python scripts/spike_explore.py

1. ブラウザが開くので、画面上でMicrosoftアカウントにログインしてください。
2. ターミナルで Enter を押すと、6種類のセレクタ候補を探して件数を表示します。
3. 質問を1つ入力すると、Copilotに送信し、回答が落ち着くのを待ってから
   回答全体のHTMLとスクリーンショットを tests/fixtures/ に保存します。
   コードブロックを含む回答を1つ、含まない回答を複数など、条件を変えて
   3回以上繰り返し実行してください(spec の完了条件)。

見つかったセレクタは config/selectors.yaml に書き戻してください。
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import Page, async_playwright

# 会社アカウント(m365.cloud.microsoft)を試す場合は、実行時に
# COPILOT_URL / PROFILE_DIR を環境変数で指定する(個人アカウントの
# プロファイルと混ぜないよう、PROFILE_DIRは別名にすること)。
#   COPILOT_URL=https://m365.cloud.microsoft/chat PROFILE_DIR=.work-profile \
#     uv run python scripts/spike_explore.py
COPILOT_URL = os.environ.get("COPILOT_URL", "https://copilot.microsoft.com/")
PROFILE_DIR = Path(os.environ.get("PROFILE_DIR", ".spike-profile"))
FIXTURES_DIR = Path("tests/fixtures")

# config/selectors.yaml の6種類に対応する候補。実際の画面で件数を確認し、
# 1件だけヒットする(かつ役割に合う)ものを selectors.yaml に採用する。
CANDIDATE_SELECTORS: dict[str, list[str]] = {
    "input": [
        "textarea",
        "[role='textbox']",
        "[contenteditable='true']",
    ],
    "send_button": [
        "button[aria-label*='Submit' i]",
        "button[aria-label*='送信' i]",
        "button[type='submit']",
    ],
    "stop_button": [
        "button[aria-label*='Stop' i]",
        "button[aria-label*='停止' i]",
    ],
    "answer": [
        "[data-content='ai-message']",
        ".ac-textBlock",
        "[data-testid*='message' i]",
    ],
    "new_chat_button": [
        "button[aria-label*='New' i]",
        "button[aria-label*='新しい' i]",
    ],
    "login_indicator": [
        "[data-testid='user-avatar']",
        "img[alt*='avatar' i]",
        "button[aria-label*='Account' i]",
    ],
}


async def _report_candidates(page: Page) -> None:
    lines = ["=== セレクタ候補の調査結果 ==="]
    for name, candidates in CANDIDATE_SELECTORS.items():
        lines.append(f"\n[{name}]")
        for selector in candidates:
            try:
                count = await page.locator(selector).count()
            except Exception as exc:  # noqa: BLE001
                lines.append(f"  {selector!r}: エラー ({exc})")
                continue
            if count:
                lines.append(f"  {selector!r}: {count} 件 見つかりました")
            else:
                lines.append(f"  {selector!r}: 0件")

    report = "\n".join(lines)
    print("\n" + report)

    report_path = FIXTURES_DIR / "selector_candidates.txt"
    report_path.write_text(report + "\n", encoding="utf-8")
    print(f"\n(この結果は {report_path} にも保存しました)")


async def _find_input_selector(page: Page) -> str | None:
    """CANDIDATE_SELECTORS['input'] のうち、実際に1件以上ヒットする最初のものを返す。"""
    for selector in CANDIDATE_SELECTORS["input"]:
        try:
            if await page.locator(selector).count() > 0:
                return selector
        except Exception:  # noqa: BLE001
            continue
    return None


async def _send_and_capture(page: Page, question: str) -> None:
    selector = await _find_input_selector(page)
    if selector is None:
        print("入力欄が見つかりませんでした。")
        print("ブラウザ側で手動で質問を入力・送信してから Enter を押してください。")
        input()
    else:
        try:
            input_box = page.locator(selector).first
            await input_box.click()
            await input_box.fill(question)
            await page.keyboard.press("Enter")
        except Exception as exc:  # noqa: BLE001
            print(f"自動入力に失敗しました({selector!r}): {exc}")
            print("ブラウザ側で手動で質問を入力・送信してから Enter を押してください。")
            input()

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    # 送信直後、生成中(「停止」ボタンが出ているはず)の状態を自動で保存する。
    await asyncio.sleep(1.5)
    during_path = FIXTURES_DIR / f"spike_{timestamp}_during.html"
    during_path.write_text(await page.content(), encoding="utf-8")
    print(f"保存しました(生成中): {during_path}")

    print("\n回答が落ち着くまで待って、手元で確認したら Enter を押してください...")
    input()

    html_path = FIXTURES_DIR / f"spike_{timestamp}_done.html"
    png_path = FIXTURES_DIR / f"spike_{timestamp}_done.png"

    html_path.write_text(await page.content(), encoding="utf-8")
    await page.screenshot(path=str(png_path), full_page=True)
    print(f"保存しました: {html_path}")
    print(f"保存しました: {png_path}")


async def main() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless=False, viewport={"width": 1280, "height": 900}
        )
        page = await context.new_page()
        await page.goto(COPILOT_URL)

        input("\nブラウザでログインを終えたら Enter を押してください... ")
        await _report_candidates(page)

        while True:
            question = input("\n送信する質問を入力してください(空欄で終了): ").strip()
            if not question:
                break
            await _send_and_capture(page, question)

        input("\n確認が終わったら Enter を押すとブラウザを閉じます... ")
        await context.close()


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        print("Python 3.11 以上が必要です")
        sys.exit(1)
    asyncio.run(main())
