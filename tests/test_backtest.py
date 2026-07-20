"""Tests for the backtest engine, cost model and metrics."""
from datetime import datetime, timedelta, timezone

from app.backtest.cost_model import CostModel
from app.backtest.engine import BacktestEngine, BacktestTrade
from app.backtest.metrics import compute_metrics, max_drawdown, monthly_returns
from app.core.config import RiskConfig, TrailingConfig
from app.core.enums import SignalDirection
from app.core.models import Candle, Signal
from app.engine.signal_engine import SignalEngine
from app.strategies.base import Strategy
from app.strategies.registry import StrategyRegistry

T0 = datetime(2026, 6, 27, 9, 20, tzinfo=timezone.utc)


def candle(price, i, high=None, low=None, openp=None):
    return Candle(symbol="OPT", interval_sec=60,
                  open=openp if openp is not None else price,
                  high=high if high is not None else price + 0.5,
                  low=low if low is not None else price - 0.5,
                  close=price, volume=1000,
                  start_time=T0 + timedelta(minutes=i), complete=True)


class StubBull(Strategy):
    name = "stub"
    def evaluate(self, c):
        return Signal(source="stub", direction=SignalDirection.BULLISH,
                      confidence=1.0, timestamp=c.start_time)


def make_engine():
    reg = StrategyRegistry()
    reg.register(StubBull())
    se = SignalEngine(min_votes=1, min_confidence=0.5)
    return BacktestEngine(
        registry=reg, signal_engine=se,
        trailing=TrailingConfig(initial_sl_points=3, activation_points=3, trail_gap_points=0.5),
        risk=RiskConfig(capital=100000, lot_size=75, risk_per_trade_pct=1.0, max_trades_per_day=50),
        cost=CostModel(slippage_pct=0.0, brokerage_per_order=0.0, tax_pct=0.0),
        symbol="OPT",
    )


def test_cost_model_slippage_and_charges():
    cm = CostModel(slippage_pct=1.0, brokerage_per_order=20, tax_pct=0.1)
    assert cm.fill_buy(100) == 101.0
    assert cm.fill_sell(100) == 99.0
    # charges: 40 brokerage + 0.1% of (30000+30000) = 40 + 60 = 100
    assert cm.charges(30000, 30000) == 100.0


def test_backtest_captures_a_trailing_profit():
    eng = make_engine()
    # rise from 100 to 110, then a drop that breaks the trailed stop
    candles = [candle(100 + i, i) for i in range(11)]            # 100..110
    candles.append(candle(108, 11, high=109, low=107))          # drop -> stop hit
    candles.append(candle(107, 12))
    res = eng.run(candles)

    assert len(res.trades) >= 1
    first = res.trades[0]
    assert first.entry_price > 100                              # filled next bar (~101)
    assert first.net_pnl > 0                                    # trailed into a profit
    assert first.reason in ("sl_hit", "square_off")


def test_costs_reduce_pnl():
    no_cost = make_engine()
    candles = [candle(100 + i, i) for i in range(11)] + [candle(107, 11, high=108, low=106)]
    pnl_no_cost = no_cost.run(candles).trades[0].net_pnl

    with_cost = make_engine()
    with_cost.cost = CostModel(slippage_pct=0.2, brokerage_per_order=20, tax_pct=0.05)
    pnl_with_cost = with_cost.run(candles).trades[0].net_pnl
    assert pnl_with_cost < pnl_no_cost


def test_metrics_on_known_trades():
    trades = [
        BacktestTrade(T0, T0 + timedelta(hours=1), 100, 110, 75, 750, 0, 750, "sl_hit"),
        BacktestTrade(T0 + timedelta(days=1), T0 + timedelta(days=1, hours=1),
                      100, 95, 75, -375, 0, -375, "sl_hit"),
    ]
    m = compute_metrics(trades, capital=100000)
    assert m["trades"] == 2
    assert m["wins"] == 1 and m["losses"] == 1
    assert m["win_rate"] == 0.5
    assert m["net_pnl"] == 375
    assert m["profit_factor"] == round(750 / 375, 2)
    assert "sharpe" in m and "max_drawdown_pct" in m


def test_max_drawdown_simple():
    # peak 110 then down to 90 -> dd = (110-90)/110
    curve = [100, 110, 90, 105]
    assert round(max_drawdown(curve), 4) == round((110 - 90) / 110, 4)


def test_monthly_returns_grouping():
    trades = [
        BacktestTrade(T0, datetime(2026, 6, 27, tzinfo=timezone.utc), 100, 110, 75, 0, 0, 500, "x"),
        BacktestTrade(T0, datetime(2026, 7, 2, tzinfo=timezone.utc), 100, 110, 75, 0, 0, 300, "x"),
    ]
    mr = monthly_returns(trades)
    assert mr["2026-06"] == 500 and mr["2026-07"] == 300