"""Average True Range (Wilder). Used internally by Supertrend, but also useful
on its own as a volatility measure for the market filters later.
"""
from typing import Optional

from app.core.models import Candle
from app.indicators.base import Indicator


class ATR(Indicator):
    def __init__(self, period: int = 10) -> None:
        self.period = period
        self._prev_close: Optional[float] = None
        self._atr: Optional[float] = None
        self._trs: list[float] = []
        self.value: Optional[float] = None

    def update(self, candle: Candle) -> Optional[float]:
        if self._prev_close is None:
            tr = candle.high - candle.low
        else:
            tr = max(
                candle.high - candle.low,
                abs(candle.high - self._prev_close),
                abs(candle.low - self._prev_close),
            )
        self._prev_close = candle.close

        if self._atr is None:
            self._trs.append(tr)
            if len(self._trs) < self.period:
                return None
            self._atr = sum(self._trs) / self.period
        else:
            self._atr = (self._atr * (self.period - 1) + tr) / self.period

        self.value = self._atr
        return self.value

    @property
    def ready(self) -> bool:
        return self.value is not None