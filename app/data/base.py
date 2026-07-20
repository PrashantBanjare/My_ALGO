"""The data-source swap point.

A feed is just an async stream of Ticks. The engine never knows whether ticks
come from a live websocket (paper/live) or a historical file (backtest) -- it
only depends on this interface. That is what lets one engine run all three modes.
""" 
from abc import ABC, abstractmethod
from typing import AsyncIterator

from app.core.models import Tick


class MarketDataFeed(ABC):
    @abstractmethod
    async def stream(self) -> AsyncIterator[Tick]:
        """Yield ticks as they arrive (live) or as fast as possible (backtest)."""
        raise NotImplementedError
        yield  # pragma: no cover  (makes this an async generator for type checkers)

    async def connect(self) -> None:
        """Optional: open the websocket / file handle."""

    async def disconnect(self) -> None:
        """Optional: clean shutdown."""