"""Proves the candle builder produces correct OHLCV and closes bars on time."""
from datetime import datetime, timedelta, timezone

from app.core.models import Tick
from app.data.candles import CandleBuilder, _floor_to_interval


def _tick(symbol, ltp, cum_volume, ts):
    return Tick(symbol=symbol, ltp=ltp, cum_volume=cum_volume, timestamp=ts)


def test_floor_to_interval():
    ts = datetime(2026, 6, 27, 9, 20, 37, tzinfo=timezone.utc)
    floored = _floor_to_interval(ts, 60)
    assert floored == datetime(2026, 6, 27, 9, 20, 0, tzinfo=timezone.utc)


def test_single_candle_ohlc_and_volume():
    b = CandleBuilder(interval_sec=60)
    t0 = datetime(2026, 6, 27, 9, 20, 0, tzinfo=timezone.utc)

    assert b.on_tick(_tick("NIFTY", 100, 1000, t0)) is None
    assert b.on_tick(_tick("NIFTY", 105, 1200, t0 + timedelta(seconds=10))) is None
    assert b.on_tick(_tick("NIFTY", 98, 1500, t0 + timedelta(seconds=20))) is None
    assert b.on_tick(_tick("NIFTY", 102, 1800, t0 + timedelta(seconds=30))) is None

    # forming bar reflects the ticks so far
    assert b.current.open == 100
    assert b.current.high == 105
    assert b.current.low == 98
    assert b.current.close == 102
    assert b.current.volume == 1800 - 1000   # cumulative delta within the bar
    assert b.current.complete is False


def test_bar_closes_on_new_minute():
    b = CandleBuilder(interval_sec=60)
    t0 = datetime(2026, 6, 27, 9, 20, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 6, 27, 9, 21, 5, tzinfo=timezone.utc)  # next minute

    b.on_tick(_tick("NIFTY", 100, 1000, t0))
    b.on_tick(_tick("NIFTY", 103, 1400, t0 + timedelta(seconds=30)))

    closed = b.on_tick(_tick("NIFTY", 110, 1600, t1))  # crosses into next bar

    assert closed is not None
    assert closed.complete is True
    assert closed.open == 100
    assert closed.high == 103
    assert closed.close == 103
    assert closed.volume == 1400 - 1000

    # a brand new bar is now forming for the next minute
    assert b.current.open == 110
    assert b.current.complete is False


def test_position_pnl():
    from app.core.enums import OptionType, Side
    from app.core.models import Position
    p = Position(
        symbol="NIFTY24500CE", option_type=OptionType.CE, side=Side.BUY,
        qty=75, entry_price=100, entry_time=datetime.now(),
        ltp=104, stop_loss=102.5, highest_price=105,
    )
    assert p.unrealized_pnl == (104 - 100) * 75