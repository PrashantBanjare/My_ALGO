"""Volume confirmation.

Compares the current candle's volume to a rolling average of the previous N
candles. `confirmed` is True when the current volume is at least `multiplier`x
the average -- i.e. a move backed by real participation, not a thin-volume fakeout.
"""
from collections import deque
from typing import Optional

from app.core.models import Candle
from app.indicators.base import Indicator


class VolumeConfirmation(Indicator):
    def __init__(self, period: int = 20, multiplier: float = 1.5) -> None:
        self.period = period
        self.multiplier = multiplier
        self._vols: deque[int] = deque(maxlen=period)
        self.value: Optional[float] = None     # current volume / rolling average
        self.confirmed: bool = False

    def update(self, candle: Candle) -> Optional[float]:
        if self._vols:
            avg = sum(self._vols) / len(self._vols)
            self.value = candle.volume / avg if avg > 0 else 0.0
            self.confirmed = self.value >= self.multiplier
        self._vols.append(candle.volume)
        return self.value

    @property
    def ready(self) -> bool:
        return len(self._vols) >= self.period