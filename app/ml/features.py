"""Feature engineering for the ML model.

Turns the same indicators the strategies use into a numeric feature vector per
candle. Streaming, like everything else: feed closed candles in order and it
returns a feature row once all indicators are warmed up (None before that).

Keeping the feature set small and interpretable (momentum, trend, RSI, VWAP gap,
Supertrend sign, volume, volatility) makes the model easier to trust and debug --
important when it can veto a trade.
"""
from typing import List, Optional

from app.core.models import Candle
from app.indicators.atr import ATR
from app.indicators.ema import EMA
from app.indicators.rsi import RSI
from app.indicators.supertrend import Supertrend
from app.indicators.volume import VolumeConfirmation
from app.indicators.vwap import VWAP

FEATURE_NAMES = [
    "ret_1", "ema_gap", "rsi", "vwap_gap", "supertrend_dir", "vol_ratio", "atr_pct",
]


class FeatureBuilder:
    def __init__(self, ema_fast: int = 9, ema_slow: int = 21, rsi_period: int = 14,
                 st_period: int = 10, st_mult: float = 3.0,
                 vol_period: int = 20, atr_period: int = 14) -> None:
        self.ema_fast = EMA(ema_fast)
        self.ema_slow = EMA(ema_slow)
        self.rsi = RSI(rsi_period)
        self.vwap = VWAP()
        self.st = Supertrend(st_period, st_mult)
        self.vol = VolumeConfirmation(vol_period)
        self.atr = ATR(atr_period)
        self._prev_close: Optional[float] = None

    def update(self, candle: Candle) -> Optional[List[float]]:
        f = self.ema_fast.update(candle)
        s = self.ema_slow.update(candle)
        r = self.rsi.update(candle)
        v = self.vwap.update(candle)
        self.st.update(candle)
        self.vol.update(candle)
        a = self.atr.update(candle)

        ready = (self.ema_fast.ready and self.ema_slow.ready and self.rsi.ready
                 and self.vwap.ready and self.st.ready and self.atr.ready
                 and self._prev_close is not None)

        prev = self._prev_close
        self._prev_close = candle.close
        if not ready:
            return None

        close = candle.close
        ret_1 = (close - prev) / prev if prev else 0.0
        ema_gap = (f - s) / close if close else 0.0
        rsi_n = r / 100.0
        vwap_gap = (close - v) / v if v else 0.0
        st_dir = 1.0 if self.st.direction == "bullish" else -1.0
        vol_ratio = self.vol.value if self.vol.value is not None else 1.0
        atr_pct = a / close if close else 0.0

        return [ret_1, ema_gap, rsi_n, vwap_gap, st_dir, vol_ratio, atr_pct]