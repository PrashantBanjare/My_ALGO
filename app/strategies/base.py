"""Base class for every strategy.

A strategy owns one or more indicators, consumes a closed candle, and returns a
Signal (its directional vote + a confidence 0..1) or None if it has no opinion
this candle. It never places orders -- it only votes. The signal engine (Step 5)
collects these votes; the risk engine (Step 6) decides whether to act.
"""
from abc import ABC, abstractmethod
from typing import Optional

from app.core.models import Candle, Signal


class Strategy(ABC):
    name: str = "base"

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled

    def update(self, candle: Candle) -> Optional[Signal]:
        """Public entry point. Respects the on/off switch, then delegates."""
        if not self.enabled:
            return None
        return self.evaluate(candle)

    @abstractmethod
    def evaluate(self, candle: Candle) -> Optional[Signal]:
        """Strategy-specific logic. Return a Signal or None."""