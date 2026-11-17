from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import BrowserContext, Page, TimeoutError as PlaywrightTimeoutError, async_playwright

from .errors import DriverOperationError, LoginRequiredError
from .models import DriverStatus
from .reader import ResponseReader
from .selectors import Selectors

logger = logging.getLogger(__name__)

# ChromeがCDP用に実際にbindする内部専用ポート。外部に公開するポート
# (settings.cdp_port、既定9222)とは別にする。理由は start() 参照。
_CDP_INTERNAL_PORT = 9223


class CopilotDriver:
    """ブラウザの起動・終了、ログイン判定、新しい会話の開始、プロンプト送信、生成停止。

    画面セレクタは Selectors(config/selectors.yaml)から読み込む。実際の
    Copilot Web(2026-11-17時点)で動作確認済み。
    """

    def __init__(
        self,
        *,
        copilot_url: str,
        profile_dir: str,
        selectors: Selectors,
        reader: ResponseReader,
        min_interval_s: float = 3.0,
        cdp_port: int | None = None,
    ) -> None:
        self._copilot_url = copilot_url
        self._profile_dir = profile_dir
        self._selectors = selectors
        self._reader = reader
        self._min_interval_s = min_interval_s
        self._cdp_port = cdp_port
        # 失敗時のスクリーンショット/HTML保存先。プロファイルと同じ親
        # ディレクトリに置く(コンテナでは /data/profile → /data/debug、
        # ローカル検証では .spike-profile → ./debug になる)。
        self._debug_dir = Path(profile_dir).parent / "debug"
        self._playwright = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._last_send_at: float | None = None

    async def start(self) -> None:
        # 初回ログイン・CAPTCHA対応はVNCではなくChrome DevTools Protocol
        # (chrome://inspect からの接続)で行う。Chrome M113以降は
        # --remote-debugging-address=0.0.0.0 を指定しても強制的に
        # 127.0.0.1 にしかbindされず、Dockerのポート転送が届かない
        # (Chromium Issue 1425667、WontFix)。そのためChrome自身は内部専用
        # ポート(_CDP_INTERNAL_PORT)にbindし、socat(docker/supervisord.conf)
        # が外部公開用の CDP_PORT からそこへTCP中継する。
        args = (
            [
                f"--remote-debugging-port={_CDP_INTERNAL_PORT}",
                "--remote-allow-origins=*",
            ]
            if self._cdp_port
            else []
        )
        # selectors.yaml の一部は日本語のaria-label前提のため、ブラウザの
        # 表示言語をコンテナの環境によらず日本語に固定する(OSのロケール
        # 設定次第でCopilotのUIが英語になり、セレクタが見つからなくなる
        # ことがあった)。
        args.append("--lang=ja-JP")
        self._playwright = await async_playwright().start()
        self._context = await self._playwright.chromium.launch_persistent_context(
            self._profile_dir,
            headless=False,
            viewport={"width": 1280, "height": 900},
            locale="ja-JP",
            args=args,
        )
        self._page = await self._context.new_page()
        await self._page.goto(self._copilot_url)
        await self._dismiss_landing_page_if_present()

    async def _dismiss_landing_page_if_present(self) -> None:
        """copilot.microsoft.com はログイン済みでも、まず宣伝用のランディング
        ページ(「Sign in」ボタンのあるページ)を経由することがある。
        スパイク調査時は人が手動でこのボタンを押していたため気づかなかった。
        ログイン済みであればクリックするだけでチャット画面へ戻れるはず。
        """
        if self._page is None:
            return
        sign_in = self._page.locator("#copilotcom-hero-signin")
        try:
            await sign_in.wait_for(state="visible", timeout=5_000)
        except PlaywrightTimeoutError:
            return  # ランディングページではない(既にチャット画面など)
        with contextlib.suppress(Exception):
            await sign_in.click()
        # サインインが複数回のリダイレクトを挟むことがあるため、
        # load_state ではなく「実際にチャットの入力欄が使えるようになったか」
        # で判断する。
        with contextlib.suppress(Exception):
            await self._page.locator(self._selectors.input).first.wait_for(
                state="visible", timeout=20_000
            )

    async def stop(self) -> None:
        if self._context is not None:
            await self._context.close()
        if self._playwright is not None:
            await self._playwright.stop()

    async def status(self, *, timeout_ms: int = 10_000) -> DriverStatus:
        if self._page is None:
            return DriverStatus.ERROR
        try:
            # goto直後はSPAの描画が終わっておらず、ログイン済みでも
            # login_indicator がまだDOMに無いことがあるため、is_visible()
            # で即判定せず、現れるまで少し待つ。
            await self._page.locator(self._selectors.login_indicator).first.wait_for(
                state="visible", timeout=timeout_ms
            )
            return DriverStatus.READY
        except PlaywrightTimeoutError:
            return DriverStatus.LOGIN_REQUIRED
        except Exception:  # noqa: BLE001
            return DriverStatus.ERROR

    async def new_conversation(self) -> None:
        if self._page is None:
            raise DriverOperationError("new_conversation")
        try:
            new_chat_button = self._page.locator(self._selectors.new_chat_button).first
            await new_chat_button.wait_for(state="visible", timeout=10_000)
            await new_chat_button.click()
        except Exception as exc:  # noqa: BLE001
            await self._dump_debug_snapshot("new_conversation_failed")
            raise DriverOperationError("new_conversation", cause=exc) from exc

    async def send(self, prompt: str) -> AsyncIterator[str]:
        if self._page is None:
            raise DriverOperationError("send")

        # 送信と送信の間に最低 MIN_INTERVAL_S は空ける。連打による利用制限の
        # リスクを避けるためだけでなく、前回の回答が終わった直後はCopilot側
        # の後処理(出典表示の確定など)がまだ終わっておらず、送信ボタンが
        # 見た目は押せても反応しない瞬間があることが分かったため。
        await self._wait_for_min_interval()

        status = await self.status()
        if status is DriverStatus.LOGIN_REQUIRED:
            await self._dump_debug_snapshot("login_required")
            raise LoginRequiredError("Copilot へのログインが必要です(noVNCで対応してください)")

        answer_count_before = await self._page.locator(self._selectors.answer).count()

        try:
            input_box = self._page.locator(self._selectors.input).first
            await input_box.click()
            await input_box.fill(prompt)
            # Enterキーでの送信は会話の続き(2通目以降)では効かないことが
            # あった(文字が入るだけで送信されない)。文字を入れた後にだけ
            # 現れる送信ボタンを明示的にクリックする。
            send_button = self._page.locator(self._selectors.send_button).first
            await send_button.wait_for(state="visible", timeout=5_000)
            self._last_send_at = time.monotonic()
            await send_button.click()
        except Exception as exc:  # noqa: BLE001
            raise DriverOperationError("send", cause=exc) from exc

        # .last ではなく、送信前の件数で「新しく増える1件目」を明示的に
        # 指定する。送信直後は同じ要素が一瞬複製されることがあり、.last
        # だけでは前回の回答を読み続けてしまう(内容が混ざる)ことがある
        # ため。
        answer_locator = self._page.locator(self._selectors.answer).nth(answer_count_before)
        stop_locator = self._page.locator(self._selectors.stop_button).first

        # 送信が実際に受理され、生成が始まった(停止ボタンが出た)ことを
        # 確認する。出ない場合は送信に失敗している可能性が高いので、
        # デバッグ用のスナップショットを残して分かるようにする。
        try:
            await stop_locator.wait_for(state="visible", timeout=10_000)
        except PlaywrightTimeoutError:
            answer_count_after = await self._page.locator(self._selectors.answer).count()
            await self._dump_debug_snapshot(
                f"send_not_started_before{answer_count_before}_after{answer_count_after}"
            )
            logger.warning("stop_button が現れませんでした。送信ボタンのクリックが効いていない可能性があります。")

        async for chunk in self._reader.stream(answer_locator, stop_locator):
            yield chunk

    async def _wait_for_min_interval(self) -> None:
        if self._last_send_at is None:
            return
        elapsed = time.monotonic() - self._last_send_at
        remaining = self._min_interval_s - elapsed
        if remaining > 0:
            await asyncio.sleep(remaining)

    async def _dump_debug_snapshot(self, label: str) -> None:
        """失敗時にスクリーンショットとHTMLを保存する(原因調査用)。"""
        if self._page is None:
            return
        self._debug_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        with contextlib.suppress(Exception):
            await self._page.screenshot(
                path=str(self._debug_dir / f"{timestamp}_{label}.png"), full_page=True
            )
        with contextlib.suppress(Exception):
            html = await self._page.content()
            (self._debug_dir / f"{timestamp}_{label}.html").write_text(html, encoding="utf-8")
        logger.warning("debug snapshot saved: %s/%s_%s.*", self._debug_dir, timestamp, label)

    async def stop_generation(self) -> None:
        if self._page is None:
            return
        with contextlib.suppress(Exception):
            await self._page.locator(self._selectors.stop_button).first.click()
