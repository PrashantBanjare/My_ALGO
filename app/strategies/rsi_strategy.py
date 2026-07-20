"""RSI momentum strategy.

Default behaviour: RSI above the midline (50) = bullish momentum, below = bearish.
Optional `overbought`/`oversold` guards suppress signals when the move is already
over-extended (so you don't buy CE at the top). Set those to flip this into a
mean-reversion strategy instead -- it's all config.
"""
from typing import Optional

from app.core.models import Candle, Signal
from app.core.enums import SignalDirection
from app.indicators.rsi import RSI
from app.strategies.base import Strategy


class RSIStrategy(Strategy):
    name = "rsi"

    def __init__(self, period: int = 14, midline: float = 50.0,
                 neutral_band: float = 0.0,
                 overbought: Optional[float] = None,
                 oversold: Optional[float] = None,
                 enabled: bool = True) -> None:
        super().__init__(enabled)
        self.rsi = RSI(period)
        self.midline = midline
        self.neutral_band = neutral_band
        self.overbought = overbought
        self.oversold = oversold

    def evaluate(self, candle: Candle) -> Optional[Signal]:
        r = self.rsi.update(candle)
        if not self.rsi.ready:
            return None

        # don't chase an over-extended move
        if self.overbought is not None and r >= self.overbought:
            return None
        if self.oversold is not None and r <= self.oversold:
            return None

        if r > self.midline + self.neutral_band:
            direction = SignalDirection.BULLISH
        elif r < self.midline - self.neutral_band:
            direction = SignalDirection.BEARISH
        else:
            return None

        conf = min(abs(r - self.midline) / 50.0, 1.0)
        return Signal(source=self.name, direction=direction, confidence=conf,
                      timestamp=candle.start_time, meta={"rsi": round(r, 2)})