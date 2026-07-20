"""Price action strategy (basic).

A simple, transparent starting point: a strong candle that closes in the top of
its range with an up body = bullish conviction; closing in the bottom with a down
body = bearish. This is intentionally minimal -- swap in engulfing patterns,
pin bars, etc. later without touching the rest of the system.
"""
from typing import Optional

from app.core.models import Candle, Signal
from app.core.enums import SignalDirection
from app.strategies.base import Strategy


class PriceActionStrategy(Strategy):
    name = "price_action"

    def __init__(self, strength: float = 0.66, enabled: bool = True) -> None:
        # strength = how close to the extreme the close must be (0.66 = top/bottom third)
        super().__init__(enabled)
        self.strength = strength

    def evaluate(self, candle: Candle) -> Optional[Signal]:
        rng = candle.high - candle.low
        if rng <= 0:
            return None

        close_pos = (candle.close - candle.low) / rng   # 0 = at low, 1 = at high
        bull_body = candle.close > candle.open
        bear_body = candle.close < candle.open

        if close_pos >= self.strength and bull_body:
            conf = close_pos
            return Signal(source=self.name, direction=SignalDirection.BULLISH,
                          confidence=conf, timestamp=candle.start_time)
        if close_pos <= (1 - self.strength) and bear_body:
            conf = 1 - close_pos
            return Signal(source=self.name, direction=SignalDirection.BEARISH,
                          confidence=conf, timestamp=candle.start_time)
        return None