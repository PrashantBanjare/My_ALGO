"""Tick -> Candle aggregation.

Indian broker feeds (e.g. Kite) push the day's *cumulative* volume on every tick,
so a candle's own volume is (cumulative at close) - (cumulative at open). This
builder handles that, plus the boundary logic of closing one bar and opening the
next.

Usage:
    builder = CandleBuilder(interval_sec=60)
    completed = builder.on_tick(tick)   # returns a Candle only when one *closes*
    if completed:
        ... feed it to the indicators ...

The currently-forming (incomplete) bar is always available via `builder.current`.
"""
from datetime import datetime
from typing import Dict, Optional

from app.core.models import Candle, Tick


def _floor_to_interval(ts: datetime, interval_sec: int) -> datetime:
    """Snap a timestamp down to the start of its candle bucket."""
    epoch = int(ts.timestamp())
    bucket = epoch - (epoch % interval_sec)
    return datetime.fromtimestamp(bucket, tz=ts.tzinfo)


class CandleBuilder:
    """Builds candles for a single symbol from a stream of ticks."""

    def __init__(self, interval_sec: int = 60) -> None:
        self.interval_sec = interval_sec
        self.current: Optional[Candle] = None
        self._open_cum_volume: int = 0   # cumulative volume when the bar opened

    def on_tick(self, tick: Tick) -> Optional[Candle]:
        """Update the forming candle. Returns a completed Candle when a bar closes,
        otherwise None."""
        bucket_start = _floor_to_interval(tick.timestamp, self.interval_sec)

        # First tick ever -> open the first bar.
        if self.current is None:
            self._open_new(tick, bucket_start)
            return None

        # Same bucket -> just update the forming bar.
        if bucket_start == self.current.start_time:
            self._update(tick)
            return None

        # New bucket -> close the previous bar and open a fresh one.
        completed = self._close()
        self._open_new(tick, bucket_start)
        return completed

    # --- internals -------------------------------------------------------

    def _open_new(self, tick: Tick, bucket_start: datetime) -> None:
        self._open_cum_volume = tick.cum_volume
        self.current = Candle(
            symbol=tick.symbol,
            interval_sec=self.interval_sec,
            open=tick.ltp,
            high=tick.ltp,
            low=tick.ltp,
            close=tick.ltp,
            volume=0,
            start_time=bucket_start,
            complete=False,
        )

    def _update(self, tick: Tick) -> None:
        c = self.current
        c.high = max(c.high, tick.ltp)
        c.low = min(c.low, tick.ltp)
        c.close = tick.ltp
        c.volume = max(0, tick.cum_volume - self._open_cum_volume)

    def _close(self) -> Candle:
        self.current.complete = True
        return self.current


class MultiSymbolCandleBuilder:
    """Convenience wrapper: one CandleBuilder per symbol."""

    def __init__(self, interval_sec: int = 60) -> None:
        self.interval_sec = interval_sec
        self._builders: Dict[str, CandleBuilder] = {}

    def on_tick(self, tick: Tick) -> Optional[Candle]:
        b = self._builders.get(tick.symbol)
        if b is None:
            b = self._builders[tick.symbol] = CandleBuilder(self.interval_sec)
        return b.on_tick(tick)