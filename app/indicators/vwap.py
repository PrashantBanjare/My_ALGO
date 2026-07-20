"""Volume Weighted Average Price.

VWAP is an intraday measure, so it resets at the start of each trading day. Uses
the typical price (H+L+C)/3 weighted by each candle's volume.
"""
from typing import Optional

from app.core.models import Candle
from app.indicators.base import Indicator


class VWAP(Indicator):
    def __init__(self) -> None:
        self._cum_pv = 0.0     # sum of typical_price * volume
        self._cum_vol = 0      # sum of volume
        self._day = None
        self.value: Optional[float] = None

    def update(self, candle: Candle) -> Optional[float]:
        day = candle.start_time.date()
        if self._day != day:          # new trading day -> reset
            self._day = day
            self._cum_pv = 0.0
            self._cum_vol = 0

        typical = (candle.high + candle.low + candle.close) / 3
        self._cum_pv += typical * candle.volume
        self._cum_vol += candle.volume
        self.value = self._cum_pv / self._cum_vol if self._cum_vol > 0 else candle.close
        return self.value

    @property
    def ready(self) -> bool:
        return self.value is not None