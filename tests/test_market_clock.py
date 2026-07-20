"""Tests for the market clock filters."""
from datetime import datetime, timezone

from app.core.config import MarketConfig
from app.scheduler.market_clock import MarketClock


def at(h, m):
    return datetime(2026, 6, 27, h, m, tzinfo=timezone.utc)


def clock(**kw):
    return MarketClock(MarketConfig(**kw))


def test_inside_and_outside_window():
    c = clock()  # defaults: 09:20 .. 15:05
    assert c.is_trading_window(at(10, 0))
    assert not c.is_trading_window(at(9, 0))
    assert not c.is_trading_window(at(15, 30))


def test_square_off():
    c = clock()  # square_off 15:15
    assert not c.is_square_off_time(at(15, 0))
    assert c.is_square_off_time(at(15, 20))


def test_volatility_band():
    c = clock(min_volatility_pct=0.2, max_volatility_pct=2.0)
    assert c.volatility_ok(1.0)
    assert not c.volatility_ok(0.1)    # too quiet
    assert not c.volatility_ok(3.0)    # too wild


def test_news_blackout():
    windows = [(at(11, 0), at(11, 30))]
    c = MarketClock(MarketConfig(), news_windows=windows)
    assert c.in_news_blackout(at(11, 15))
    assert not c.in_news_blackout(at(12, 0))


def test_can_enter_combines_all():
    c = clock()
    ok, why = c.can_enter(at(10, 0), volatility_pct=1.0)
    assert ok and why == ""
    ok, why = c.can_enter(at(9, 0), volatility_pct=1.0)
    assert not ok and why == "outside_trading_window"
    ok, why = c.can_enter(at(10, 0), volatility_pct=5.0)
    assert not ok and why == "volatility_out_of_range"