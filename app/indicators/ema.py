"""Exponential Moving Average. Seeded with the first close; thereafter
value = price*k + prev*(1-k), where k = 2/(period+1).
"""
from typing import Optional

from app.core.models import Candle
from app.indicators.base import Indicator


class EMA(Indicator):
    def __init__(self, period: int) -> None:
        self.period = period
        self.k = 2 / (period + 1)
        self.value: Optional[float] = None
        self._count = 0

    def update(self, candle: Candle) -> Optional[float]:
        price = candle.close
        if self.value is None:
            self.value = price
        else:
            self.value = price * self.k + self.value * (1 - self.k)
        self._count += 1
        return self.value

    @property
    def ready(self) -> bool:
        return self._count >= self.period