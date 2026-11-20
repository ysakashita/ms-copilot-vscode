from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator

from playwright.async_api import Locator, TimeoutError as PlaywrightTimeoutError

from .html_to_md import html_to_markdown

logger = logging.getLogger(__name__)


class ResponseReader:
    """回答欄のポーリング、HTML→Markdown変換、差分の取り出し、完了判定。

    「停止」ボタンが消え、本文が stable_ms 変化しなければ完了とみなす。
    RESPONSE_TIMEOUT_S で打ち切る(その場合はそこまでの内容を返す)。
    """

    def __init__(
        self,
        *,
        poll_interval_ms: int,
        stable_ms: int,
        response_timeout_s: int,
        settle_delay_s: float = 2.0,
    ) -> None:
        self._poll_interval_s = poll_interval_ms / 1000
        self._stable_s = stable_ms / 1000
        self._timeout_s = response_timeout_s
        # 本文(テキスト)が stable_ms 変化しなくなった後も、MS Copilot側では
        # 出典表示や評価ボタンの確定といった後処理がまだ続いていることが
        # あり、その間に次のメッセージを送ると送信ボタンが反応しないことが
        # 判明した。完了を返す前に少し待って、この後処理が終わるのを待つ。
        self._settle_delay_s = settle_delay_s

    async def stream(self, answer_locator: Locator, stop_button_locator: Locator) -> AsyncIterator[str]:
        """増えた分のMarkdownを順次返す。

        Markdown変換は毎回DOM全体から作り直すため、ストリーミング中に
        末尾付近の表現が変わることがある(コードブロックが閉じた瞬間など)。
        そのため「確定したブロックまで」だけを送り、最後のブロック
        (段落・リスト・コードブロックなど)は次のブロックが始まるまで
        保留する(ブロック単位の確定)。完了・タイムアウト時には残り
        全部を最後にまとめて送る。
        """
        deadline = time.monotonic() + self._timeout_s
        last_html = ""
        last_changed_at = time.monotonic()
        sent = ""

        while True:
            now = time.monotonic()
            if now >= deadline:
                async for chunk in self._flush_remaining(last_html, sent):
                    yield chunk
                return

            try:
                # inner_html() はデフォルトで要素の出現を最大30秒待つが、
                # 回答がまだ始まっていない(要素が無い)間はポーリング間隔の
                # テンポで様子を見たいので、短いタイムアウトに抑える。
                html = await answer_locator.inner_html(timeout=1000)
            except PlaywrightTimeoutError:
                html = last_html

            if html != last_html:
                last_html = html
                last_changed_at = now
                new_part, sent = self._advance(last_html, sent)
                if new_part:
                    yield new_part

            try:
                stop_visible = await stop_button_locator.is_visible()
            except Exception:  # noqa: BLE001
                stop_visible = False

            if not stop_visible and (now - last_changed_at) >= self._stable_s:
                if self._settle_delay_s > 0:
                    await asyncio.sleep(self._settle_delay_s)
                async for chunk in self._flush_remaining(last_html, sent):
                    yield chunk
                return

            await asyncio.sleep(self._poll_interval_s)

    @staticmethod
    def _advance(html: str, sent: str) -> tuple[str, str]:
        """確定した範囲まで変換し、まだ送っていない分を返す。"""
        confirmed = _confirmed_prefix(html_to_markdown(html))
        if confirmed.startswith(sent):
            return confirmed[len(sent) :], confirmed
        if confirmed != sent:
            logger.warning("confirmed markdown changed retroactively; keeping previous output")
        return "", sent

    @staticmethod
    async def _flush_remaining(html: str, sent: str) -> AsyncIterator[str]:
        """完了・タイムアウト時に、残り全部(保留していた最後の行を含む)を送る。"""
        final_markdown = html_to_markdown(html)
        if final_markdown.startswith(sent):
            remainder = final_markdown[len(sent) :]
        else:
            logger.warning(
                "final markdown does not match streamed prefix (sent=%d chars, final=%d chars)",
                len(sent),
                len(final_markdown),
            )
            remainder = final_markdown[len(sent) :] if len(final_markdown) > len(sent) else ""
        if remainder:
            yield remainder


def _confirmed_prefix(markdown: str) -> str:
    """末尾の1ブロック(まだ変わる可能性がある)を除いた、確定済みの範囲を返す。

    html_to_markdown は見出し・段落・リスト・コードブロックなどの
    ブロックをすべて空行(\\n\\n)区切りで出力する。コードブロックは
    言語名や中身がまだ表示され切っていない途中でも、毎回「閉じフェンス
    付きの完成形」として組み立て直されるため、行単位(\\n区切り)で確定
    させると、閉じフェンスが出た時点のブロックを誤って確定してしまい、
    言語名や中身が表示の途中で千切れることがある。ブロック単位
    (\\n\\n区切り)で確定させることでこれを避ける。
    """
    idx = markdown.rfind("\n\n")
    if idx == -1:
        return ""
    return markdown[: idx + 2]
