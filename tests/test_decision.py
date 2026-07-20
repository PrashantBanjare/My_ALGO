"""Tests for the decision engine -- the full entry gauntlet."""
from datetime import datetime, timezone

from app.core.config import RiskConfig, MarketConfig
from app.core.enums import OptionType, SignalDirection
from app.engine.decision import DecisionEngine
from app.engine.risk_manager import RiskManager
from app.engine.signal_engine import CombinedSignal
from app.engine.trade_manager import TradeManager
from app.scheduler.market_clock import MarketClock

NOW = datetime(2026, 6, 27, 10, 0, tzinfo=timezone.utc)


class MockSelector:
    """Returns a CE for bullish, PE for bearish, both priced at 100."""
    def select(self, direction):
        if direction == SignalDirection.BULLISH:
            return "NIFTY24500CE", OptionType.CE, 100.0
        return "NIFTY24500PE", OptionType.PE, 100.0


def build():
    risk = RiskManager(RiskConfig(capital=100000, lot_size=75, risk_per_trade_pct=1.0))
    tm = TradeManager()
    clock = MarketClock(MarketConfig())
    return DecisionEngine(risk, tm, clock, MockSelector()), risk, tm


def bullish(conf=0.8):
    return CombinedSignal(direction=SignalDirection.BULLISH, confidence=conf,
                          votes_for=3, timestamp=NOW)


def bearish(conf=0.8):
    return CombinedSignal(direction=SignalDirection.BEARISH, confidence=conf,
                          votes_for=3, timestamp=NOW)


def test_bullish_produces_ce_order():
    eng, *_ = build()
    d = eng.evaluate(bullish(), NOW, volatility_pct=1.0, ml_confidence=0.82)
    assert d.order is not None
    assert d.order.option_type == OptionType.CE
    assert d.order.qty == 300


def test_bearish_produces_pe_order():
    eng, *_ = build()
    d = eng.evaluate(bearish(), NOW, volatility_pct=1.0, ml_confidence=0.82)
    assert d.order is not None
    assert d.order.option_type == OptionType.PE


def test_ml_below_threshold_blocks():
    eng, *_ = build()
    d = eng.evaluate(bullish(), NOW, volatility_pct=1.0, ml_confidence=0.50)
    assert d.order is None
    assert "ml_below_threshold" in d.reason


def test_outside_window_blocks():
    eng, *_ = build()
    early = datetime(2026, 6, 27, 9, 0, tzinfo=timezone.utc)
    d = eng.evaluate(bullish(), early, volatility_pct=1.0, ml_confidence=0.9)
    assert d.order is None and d.reason == "outside_trading_window"


def test_existing_position_blocks():
    eng, risk, tm = build()
    tm.open("NIFTY24500CE", OptionType.CE, entry_price=100, qty=75)
    d = eng.evaluate(bullish(), NOW, volatility_pct=1.0, ml_confidence=0.9)
    assert d.order is None and d.reason == "position_already_open"


def test_no_ml_score_still_trades():
    # ML is optional; with no score supplied the rule engine alone can trade.
    eng, *_ = build()
    d = eng.evaluate(bullish(), NOW, volatility_pct=1.0)
    assert d.order is not None