"""Relative Strength Index using Wilder's smoothing (the standard).

Needs `period+1` candles to produce the first value. Returns 0..100.
"""
from typing import Optional

from app.core.models import Candle
from app.indicators.base import Indicator


class RSI(Indicator):
    def __init__(self, period: int = 14) -> None:
        self.period = period
        self._prev_close: Optional[float] = None
        self._avg_gain: Optional[float] = None
        self._avg_loss: Optional[float] = None
        self._gains: list[float] = []
        self._losses: list[float] = []
        self.value: Optional[float] = None

    def update(self, candle: Candle) -> Optional[float]:
        close = candle.close
        if self._prev_close is None:
            self._prev_close = close
            return None

        change = close - self._prev_close
        gain = max(change, 0.0)
        loss = max(-change, 0.0)
        self._prev_close = close

        if self._avg_gain is None:
            # accumulate the first `period` changes for the initial simple average
            self._gains.append(gain)
            self._losses.append(loss)
            if len(self._gains) < self.period:
                return None
            self._avg_gain = sum(self._gains) / self.period
            self._avg_loss = sum(self._losses) / self.period
        else:
            self._avg_gain = (self._avg_gain * (self.period - 1) + gain) / self.period
            self._avg_loss = (self._avg_loss * (self.period - 1) + loss) / self.period

        if self._avg_loss == 0:
            self.value = 100.0
        else:
            rs = self._avg_gain / self._avg_loss
            self.value = 100 - (100 / (1 + rs))
        return self.value

    @property
    def ready(self) -> bool:
        return self.value is not None