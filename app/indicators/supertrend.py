"""Supertrend.

Produces a trailing line plus a `direction` of "bullish" or "bearish". The
direction flip is the actual tradable signal -- when it turns bullish you lean
towards CE, bearish towards PE.

Algorithm (standard):
    hl2        = (high + low) / 2
    upperband  = hl2 + multiplier * ATR
    lowerband  = hl2 - multiplier * ATR
    final bands carry over unless price breaks them; the supertrend line follows
    whichever band the price is respecting.
"""
from typing import Optional

from app.core.models import Candle
from app.indicators.atr import ATR
from app.indicators.base import Indicator


class Supertrend(Indicator):
    def __init__(self, period: int = 10, multiplier: float = 3.0) -> None:
        self.period = period
        self.multiplier = multiplier
        self._atr = ATR(period)
        self._prev_close: Optional[float] = None
        self._prev_final_upper: Optional[float] = None
        self._prev_final_lower: Optional[float] = None
        self._prev_supertrend: Optional[float] = None
        self.value: Optional[float] = None
        self.direction: Optional[str] = None   # "bullish" / "bearish"

    def update(self, candle: Candle) -> Optional[float]:
        atr = self._atr.update(candle)
        if atr is None:                          # still warming up ATR
            self._prev_close = candle.close
            return None

        hl2 = (candle.high + candle.low) / 2
        upper = hl2 + self.multiplier * atr
        lower = hl2 - self.multiplier * atr
        close = candle.close

        if self._prev_final_upper is None:       # first computable candle
            final_upper, final_lower = upper, lower
        else:
            final_upper = (
                upper if upper < self._prev_final_upper or self._prev_close > self._prev_final_upper
                else self._prev_final_upper
            )
            final_lower = (
                lower if lower > self._prev_final_lower or self._prev_close < self._prev_final_lower
                else self._prev_final_lower
            )

        # decide which band the line follows
        if self._prev_supertrend is None or self._prev_supertrend == self._prev_final_upper:
            if close <= final_upper:
                supertrend, direction = final_upper, "bearish"
            else:
                supertrend, direction = final_lower, "bullish"
        else:  # previously following the lower band (uptrend)
            if close >= final_lower:
                supertrend, direction = final_lower, "bullish"
            else:
                supertrend, direction = final_upper, "bearish"

        self._prev_final_upper = final_upper
        self._prev_final_lower = final_lower
        self._prev_supertrend = supertrend
        self._prev_close = close
        self.value = supertrend
        self.direction = direction
        return supertrend

    @property
    def ready(self) -> bool:
        return self.value is not None