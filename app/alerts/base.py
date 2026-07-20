"""Alert sinks.

The engine calls three methods -- entry(), exit(), system() -- on whatever alert
sink it's given. This file defines that interface plus two safe defaults:

  * NoOpAlerts   -- silence (e.g. during backtests)
  * ConsoleAlerts -- logs to the standard logger (great for paper runs)

Telegram lives in telegram.py. Every sink must treat alerting as best-effort:
a failure to notify must NEVER interrupt trading.
"""
import logging
from abc import ABC, abstractmethod
from typing import List

from app.core.enums import ExitReason
from app.core.models import Position

logger = logging.getLogger("alerts")

REASON_LABEL = {
    ExitReason.SL_HIT: "STOP-LOSS HIT",
    ExitReason.TARGET: "TARGET HIT",
    ExitReason.SQUARE_OFF: "SQUARE-OFF",
    ExitReason.MANUAL: "MANUAL EXIT",
    ExitReason.SIGNAL: "SIGNAL EXIT",
}


def format_entry(p: Position) -> str:
    return (f"ENTRY  {p.option_type.value}  {p.symbol}\n"
            f"Qty {p.qty} @ {p.entry_price}\n"
            f"SL {p.stop_loss}")


def format_exit(p: Position, reason: ExitReason) -> str:
    label = REASON_LABEL.get(reason, reason.value)
    return (f"EXIT [{label}]  {p.symbol}\n"
            f"Qty {p.qty} @ {p.exit_price}\n"
            f"P&L {p.realized_pnl:+.0f}")


class AlertSink(ABC):
    @abstractmethod
    async def entry(self, position: Position) -> None: ...
    @abstractmethod
    async def exit(self, position: Position, reason: ExitReason) -> None: ...
    @abstractmethod
    async def system(self, message: str) -> None: ...


class NoOpAlerts(AlertSink):
    async def entry(self, position: Position) -> None: ...
    async def exit(self, position: Position, reason: ExitReason) -> None: ...
    async def system(self, message: str) -> None: ...


class ConsoleAlerts(AlertSink):
    """Logs alerts and keeps the last messages in memory (handy for tests/paper)."""

    def __init__(self) -> None:
        self.messages: List[str] = []

    async def _emit(self, text: str) -> None:
        self.messages.append(text)
        logger.info("ALERT: %s", text.replace("\n", " | "))

    async def entry(self, position: Position) -> None:
        await self._emit(format_entry(position))

    async def exit(self, position: Position, reason: ExitReason) -> None:
        await self._emit(format_exit(position, reason))

    async def system(self, message: str) -> None:
        await self._emit(f"SYSTEM  {message}")