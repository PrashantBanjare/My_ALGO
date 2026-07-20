"""Supertrend strategy.

Thin wrapper that turns the Supertrend indicator's direction into a Signal. The
candle where the trend flips gets full confidence (that's the entry trigger);
while the trend persists it keeps voting at a lower confidence.
"""
from typing import Optional

from app.core.models import Candle, Signal
from app.core.enums import SignalDirection
from app.indicators.supertrend import Supertrend
from app.strategies.base import Strategy


class SupertrendStrategy(Strategy):
    name = "supertrend"

    def __init__(self, period: int = 10, multiplier: float = 3.0,
                 flip_confidence: float = 1.0, hold_confidence: float = 0.7,
                 enabled: bool = True) -> None:
        super().__init__(enabled)
        self.st = Supertrend(period, multiplier)
        self.flip_confidence = flip_confidence
        self.hold_confidence = hold_confidence
        self._prev_dir: Optional[str] = None

    def evaluate(self, candle: Candle) -> Optional[Signal]:
        self.st.update(candle)
        if not self.st.ready:
            return None

        d = self.st.direction
        flipped = self._prev_dir is not None and d != self._prev_dir
        conf = self.flip_confidence if flipped else self.hold_confidence
        self._prev_dir = d

        direction = SignalDirection.BULLISH if d == "bullish" else SignalDirection.BEARISH
        return Signal(source=self.name, direction=direction, confidence=conf,
                      timestamp=candle.start_time,
                      meta={"supertrend": round(self.st.value, 2)})