"""Base class for all indicators.

Every indicator is *streaming*: you call update(candle) once per closed candle and
it returns the current value (or None until it has enough data). It keeps its own
rolling state internally, so the same object works in live trading and backtest.
"""
from abc import ABC, abstractmethod
from typing import Optional

from app.core.models import Candle


class Indicator(ABC):
    @abstractmethod
    def update(self, candle: Candle) -> Optional[float]:
        """Consume one closed candle, return the current value (None if warming up)."""

    @property
    @abstractmethod
    def ready(self) -> bool:
        """True once the indicator has seen enough candles to be trusted."""