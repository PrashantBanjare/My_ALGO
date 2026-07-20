"""Tests for the signal engine: aggregation, gates, ML hook, volume filter."""
from datetime import datetime, timezone

from app.core.enums import SignalDirection
from app.core.models import Candle, Signal
from app.engine.signal_engine import SignalEngine

T0 = datetime(2026, 6, 27, 9, 30, tzinfo=timezone.utc)


def candle(close=100, vol=1000):
    return Candle(symbol="NIFTY", interval_sec=60, open=close, high=close,
                  low=close, close=close, volume=vol, start_time=T0, complete=True)


def sig(source, direction, conf=1.0):
    return Signal(source=source, direction=direction, confidence=conf, timestamp=T0)


def test_unanimous_bullish():
    eng = SignalEngine(min_votes=2, min_confidence=0.6)
    signals = [sig("ema_cross", SignalDirection.BULLISH),
               sig("supertrend", SignalDirection.BULLISH)]
    out = eng.evaluate(signals, candle())
    assert out and out.direction == SignalDirection.BULLISH
    assert out.confidence == 1.0
    assert out.votes_for == 2


def test_dominant_side_wins():
    eng = SignalEngine(min_votes=2, min_confidence=0.6)
    signals = [sig("ema_cross", SignalDirection.BULLISH, 1.0),
               sig("rsi", SignalDirection.BULLISH, 1.0),
               sig("vwap", SignalDirection.BEARISH, 1.0)]
    out = eng.evaluate(signals, candle())
    assert out.direction == SignalDirection.BULLISH
    assert abs(out.confidence - (2 / 3)) < 1e-9   # 2 bull vs 1 bear


def test_min_votes_gate_blocks_lone_signal():
    eng = SignalEngine(min_votes=2, min_confidence=0.6)
    out = eng.evaluate([sig("ema_cross", SignalDirection.BULLISH)], candle())
    assert out is None


def test_min_confidence_gate():
    eng = SignalEngine(min_votes=2, min_confidence=0.75)
    signals = [sig("a", SignalDirection.BULLISH, 1.0),
               sig("b", SignalDirection.BULLISH, 1.0),
               sig("c", SignalDirection.BEARISH, 1.0)]
    # confidence 2/3 = 0.667 < 0.75 -> blocked
    assert eng.evaluate(signals, candle()) is None


def test_ml_signal_counts_as_a_vote():
    eng = SignalEngine(min_votes=2, min_confidence=0.6)
    signals = [sig("ema_cross", SignalDirection.BULLISH)]
    ml = sig("ml_model", SignalDirection.BULLISH, 0.9)
    out = eng.evaluate(signals, candle(), ml_signal=ml)
    assert out and out.direction == SignalDirection.BULLISH
    assert "ml_model" in out.contributors


def test_volume_filter_blocks_until_confirmed():
    eng = SignalEngine(min_votes=1, min_confidence=0.6,
                       require_volume=True, volume_period=3, volume_multiplier=1.5)
    s = [sig("a", SignalDirection.BULLISH), sig("b", SignalDirection.BULLISH)]
    # warm up volume baseline with normal volume -> not confirmed -> blocked
    for _ in range(3):
        assert eng.evaluate(s, candle(vol=1000)) is None
    # volume spike -> confirmed -> allowed
    out = eng.evaluate(s, candle(vol=5000))
    assert out is not None and out.volume_confirmed is True