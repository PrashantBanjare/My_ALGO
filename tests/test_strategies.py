"""Tests for each strategy and the registry's enable/disable behaviour."""
from datetime import datetime, timedelta, timezone

from app.core.enums import SignalDirection
from app.core.models import Candle
from app.strategies import (
    EMACrossStrategy, VWAPStrategy, RSIStrategy, SupertrendStrategy,
    PriceActionStrategy, build_default_registry,
)

T0 = datetime(2026, 6, 27, 9, 20, tzinfo=timezone.utc)


def candle(o, h, l, c, v=1000, i=0):
    return Candle(symbol="NIFTY", interval_sec=60, open=o, high=h, low=l,
                  close=c, volume=v, start_time=T0 + timedelta(minutes=i),
                  complete=True)


def _rising(strat, n=40):
    sig = None
    for k in range(n):
        p = 100 + k
        sig = strat.update(candle(p, p + 0.5, p - 0.5, p, i=k))
    return sig


def _falling(strat, n=40):
    sig = None
    for k in range(n):
        p = 200 - k
        sig = strat.update(candle(p, p + 0.5, p - 0.5, p, i=k))
    return sig


def test_ema_cross_bullish_on_uptrend():
    sig = _rising(EMACrossStrategy(fast=5, slow=10))
    assert sig and sig.direction == SignalDirection.BULLISH


def test_ema_cross_bearish_on_downtrend():
    sig = _falling(EMACrossStrategy(fast=5, slow=10))
    assert sig and sig.direction == SignalDirection.BEARISH


def test_vwap_bullish_above_line():
    s = VWAPStrategy()
    s.update(candle(100, 100, 100, 100, v=1000, i=0))
    sig = s.update(candle(110, 110, 110, 110, v=1000, i=1))  # well above vwap
    assert sig and sig.direction == SignalDirection.BULLISH


def test_rsi_bullish_on_uptrend():
    sig = _rising(RSIStrategy(period=14))
    assert sig and sig.direction == SignalDirection.BULLISH


def test_supertrend_bullish_on_rally():
    sig = _rising(SupertrendStrategy(period=5, multiplier=2.0))
    assert sig and sig.direction == SignalDirection.BULLISH


def test_price_action_strong_bull_candle():
    s = PriceActionStrategy(strength=0.66)
    sig = s.update(candle(100, 110, 99, 109, i=0))  # closes near the high, up body
    assert sig and sig.direction == SignalDirection.BULLISH


def test_disabled_strategy_emits_nothing():
    s = EMACrossStrategy(fast=5, slow=10, enabled=False)
    assert _rising(s) is None


def test_registry_enable_disable():
    reg = build_default_registry(enabled_map={"price_action": False})
    assert reg.status()["price_action"] is False
    assert reg.status()["ema_cross"] is True

    # feed a rally; disabled strategy must not appear in collected signals
    signals = []
    for k in range(40):
        p = 100 + k
        signals = reg.update(candle(p, p + 0.5, p - 0.5, p, i=k))
    sources = {s.source for s in signals}
    assert "price_action" not in sources
    assert "ema_cross" in sources

    reg.disable("ema_cross")
    last = reg.update(candle(141, 141.5, 140.5, 141, i=41))
    assert "ema_cross" not in {s.source for s in last}