"""Market clock & filters -- the 'should we even be trading right now?' layer.

Covers your market-filter requirements:
  * trade only inside a configurable window (trade_start .. trade_end)
  * force square-off near the close (square_off_time)
  * skip when volatility is outside [min, max] (too dead or too wild)
  * skip during configured news-event blackout windows

Volatility is passed in as a percentage (e.g. ATR-as-%-of-price, or India VIX)
so this stays decoupled from how you measure it.
"""
from datetime import datetime, time
from typing import List, Optional, Tuple

from app.core.config import MarketConfig, settings


class MarketClock:
    def __init__(self, cfg: Optional[MarketConfig] = None,
                 news_windows: Optional[List[Tuple[datetime, datetime]]] = None) -> None:
        self.cfg = cfg or settings.market
        self.news_windows = news_windows or []

    def is_trading_window(self, now: datetime) -> bool:
        """True between trade_start and trade_end (inclusive of start, exclusive of end)."""
        t = now.time()
        return self.cfg.trade_start <= t < self.cfg.trade_end

    def is_square_off_time(self, now: datetime) -> bool:
        return now.time() >= self.cfg.square_off_time

    def volatility_ok(self, volatility_pct: float) -> bool:
        return self.cfg.min_volatility_pct <= volatility_pct <= self.cfg.max_volatility_pct

    def in_news_blackout(self, now: datetime) -> bool:
        return any(start <= now <= end for start, end in self.news_windows)

    def can_enter(self, now: datetime, volatility_pct: Optional[float] = None) -> Tuple[bool, str]:
        """One call the decision engine uses to gate new entries."""
        if not self.is_trading_window(now):
            return False, "outside_trading_window"
        if self.is_square_off_time(now):
            return False, "past_square_off"
        if self.in_news_blackout(now):
            return False, "news_blackout"
        if volatility_pct is not None and not self.volatility_ok(volatility_pct):
            return False, "volatility_out_of_range"
        return True, ""