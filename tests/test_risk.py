"""Tests for the risk manager: limits, circuit breaker, cooldown, sizing."""
from datetime import datetime, timedelta, timezone

from app.core.config import RiskConfig
from app.engine.risk_manager import RiskManager

NOW = datetime(2026, 6, 27, 10, 0, tzinfo=timezone.utc)


def make(**kw):
    defaults = dict(max_daily_loss=5000, max_trades_per_day=3,
                    risk_per_trade_pct=1.0, max_consecutive_losses=3,
                    revenge_trade_cooldown_sec=300, capital=100000,
                    lot_size=75, daily_profit_target=0.0)
    defaults.update(kw)
    return RiskManager(RiskConfig(**defaults))


def test_position_size_risk_capped():
    rm = make()
    # risk = 1% of 100000 = 1000; sl 3 pts; lot 75 -> floor(1000/225)=4 lots -> 300
    assert rm.position_size(entry_price=100, sl_points=3.0) == 300


def test_position_size_capital_capped_for_expensive_option():
    rm = make(capital=20000)
    # afford = floor(20000/(300*75)) = floor(0.88) = 0 -> can't take a lot
    assert rm.position_size(entry_price=300, sl_points=3.0) == 0


def test_max_trades_per_day():
    rm = make()
    for _ in range(3):
        assert rm.can_open_new_trade(NOW).allowed
        rm.register_trade_opened()
    assert not rm.can_open_new_trade(NOW).allowed


def test_daily_loss_halts():
    rm = make()
    rm.register_trade_closed(pnl=-5000, now=NOW)
    assert rm.halted
    assert not rm.can_open_new_trade(NOW + timedelta(seconds=400)).allowed


def test_consecutive_loss_circuit_breaker():
    rm = make()
    for k in range(3):
        rm.register_trade_closed(pnl=-100, now=NOW + timedelta(seconds=400 * k))
    assert rm.halted
    assert "circuit breaker" in rm.halt_reason


def test_win_resets_loss_streak():
    rm = make()
    rm.register_trade_closed(pnl=-100, now=NOW)
    rm.register_trade_closed(pnl=-100, now=NOW + timedelta(seconds=400))
    rm.register_trade_closed(pnl=+200, now=NOW + timedelta(seconds=800))
    assert rm.consecutive_losses == 0
    assert not rm.halted


def test_revenge_cooldown_blocks_then_allows():
    rm = make()
    rm.register_trade_closed(pnl=-100, now=NOW)
    # within cooldown -> blocked
    assert not rm.can_open_new_trade(NOW + timedelta(seconds=120)).allowed
    # after cooldown -> allowed
    assert rm.can_open_new_trade(NOW + timedelta(seconds=301)).allowed


def test_daily_target_stops_trading():
    rm = make(daily_profit_target=3000)
    rm.register_trade_closed(pnl=3000, now=NOW)
    assert not rm.can_open_new_trade(NOW).allowed