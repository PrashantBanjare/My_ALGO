"""Telegram alert sink.

Sends notifications to your Telegram chat via the Bot API. Two safety properties:
  * if the bot token / chat id aren't configured, it silently no-ops (so paper
    runs work without Telegram set up)
  * every send is wrapped in try/except -- a Telegram outage never touches trading

Setup: create a bot with @BotFather, get the token, and get your chat id; put both
in .env as TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.
"""
import logging
from typing import Optional

from app.alerts.base import AlertSink, format_entry, format_exit
from app.core.config import settings
from app.core.enums import ExitReason
from app.core.models import Position

logger = logging.getLogger("alerts.telegram")


class TelegramAlerts(AlertSink):
    def __init__(self, token: Optional[str] = None, chat_id: Optional[str] = None,
                 client=None) -> None:
        self.token = token if token is not None else settings.telegram_bot_token
        self.chat_id = chat_id if chat_id is not None else settings.telegram_chat_id
        self._client = client                 # inject an httpx.AsyncClient (or compatible) for tests

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    async def _send(self, text: str) -> None:
        if not self.enabled:
            return                            # not configured -> no-op
        try:
            client = self._client or self._make_client()
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            await client.post(url, json={"chat_id": self.chat_id, "text": text})
        except Exception as e:                # never let an alert failure break trading
            logger.warning("Telegram send failed: %s", e)

    def _make_client(self):
        import httpx
        return httpx.AsyncClient(timeout=5.0)

    async def entry(self, position: Position) -> None:
        await self._send(format_entry(position))

    async def exit(self, position: Position, reason: ExitReason) -> None:
        await self._send(format_exit(position, reason))

    async def system(self, message: str) -> None:
        await self._send(f"SYSTEM  {message}")