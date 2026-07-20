"""VWAP strategy.

Price above VWAP = buyers in control (bullish); below = sellers (bearish).
Confidence scales with how far price is from VWAP, capped at 1.0, so a decisive
break carries more weight than hovering on the line.
"""
from typing import Optional

from app.core.models import Candle, Signal
from app.core.enums import SignalDirection
from app.indicators.vwap import VWAP
from app.strategies.base import Strategy


class VWAPStrategy(Strategy):
    name = "vwap"

    def __init__(self, band_pct: float = 0.05, enabled: bool = True) -> None:
        # band_pct = % distance from VWAP that maps to full confidence
        super().__init__(enabled)
        self.vwap = VWAP()
        self.band_pct = band_pct

    def evaluate(self, candle: Candle) -> Optional[Signal]:
        v = self.vwap.update(candle)
        if not self.vwap.ready or v == 0:
            return None

        dist_pct = (candle.close - v) / v * 100
        conf = min(abs(dist_pct) / self.band_pct, 1.0)
        if conf == 0:
            return None

        direction = SignalDirection.BULLISH if dist_pct > 0 else SignalDirection.BEARISH
        return Signal(source=self.name, direction=direction, confidence=conf,
                      timestamp=candle.start_time, meta={"vwap": round(v, 2)})