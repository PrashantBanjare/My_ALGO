"""EMA crossover.

Fast EMA above slow EMA -> bullish bias; below -> bearish. The candle where the
crossover actually happens gets higher confidence (that's the strongest moment),
while subsequent candles keep voting in the same direction at lower confidence so
the signal engine still sees a continuous bias.
"""
from typing import Optional

from app.core.models import Candle, Signal
from app.core.enums import SignalDirection
from app.indicators.ema import EMA
from app.strategies.base import Strategy


class EMACrossStrategy(Strategy):
    name = "ema_cross"

    def __init__(self, fast: int = 9, slow: int = 21,
                 cross_confidence: float = 1.0, hold_confidence: float = 0.6,
                 enabled: bool = True) -> None:
        super().__init__(enabled)
        self.fast = EMA(fast)
        self.slow = EMA(slow)
        self.cross_confidence = cross_confidence
        self.hold_confidence = hold_confidence
        self._prev_fast: Optional[float] = None
        self._prev_slow: Optional[float] = None

    def evaluate(self, candle: Candle) -> Optional[Signal]:
        f = self.fast.update(candle)
        s = self.slow.update(candle)
        if not (self.fast.ready and self.slow.ready):
            self._prev_fast, self._prev_slow = f, s
            return None

        crossed_up = self._prev_fast is not None and self._prev_fast <= self._prev_slow and f > s
        crossed_dn = self._prev_fast is not None and self._prev_fast >= self._prev_slow and f < s
        self._prev_fast, self._prev_slow = f, s

        if f > s:
            direction = SignalDirection.BULLISH
            conf = self.cross_confidence if crossed_up else self.hold_confidence
        elif f < s:
            direction = SignalDirection.BEARISH
            conf = self.cross_confidence if crossed_dn else self.hold_confidence
        else:
            return None

        return Signal(source=self.name, direction=direction, confidence=conf,
                      timestamp=candle.start_time,
                      meta={"fast": round(f, 2), "slow": round(s, 2)})