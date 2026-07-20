"""End-to-end test: feed ticks into the engine and watch a full trade happen,
then prove a restart recovers state."""
import asyncio
from datetime import datetime, timezone

from app.broker.paper import PaperBroker
from app.core.config import MarketConfig, RiskConfig, TrailingConfig
from app.core.enums import BotState, OptionType, SignalDirection
from app.core.models import Signal, Tick
from app.engine.decision import DecisionEngine
from app.engine.loop import TradingEngine
from app.engine.risk_manager import RiskManager
from app.engine.signal_engine import SignalEngine
from app.engine.trade_manager import TradeManager
from app.execution.order_manager import OrderManager
from app.scheduler.market_clock import MarketClock
from app.state.state_store import InMemoryStateStore
from app.strategies.base import Strategy
from app.strategies.registry import StrategyRegistry


class StubBull(Strategy):
    """Always votes bullish -- makes the entry deterministic."""
    name = "stub"
    def evaluate(self, candle):
        return Signal(source="stub", direction=SignalDirection.BULLISH,
                      confidence=1.0, timestamp=candle.start_time)


class MockSelector:
    def select(self, direction):
        if direction == SignalDirection.BULLISH:
            return "NIFTYCE", OptionType.CE, 100.0
        return "NIFTYPE", OptionType.PE, 100.0


def build(store=None):
    store = store or InMemoryStateStore()
    broker = PaperBroker()
    registry = StrategyRegistry()
    registry.register(StubBull())
    signal_engine = SignalEngine(min_votes=1, min_confidence=0.5)
    risk = RiskManager(RiskConfig(capital=100000, lot_size=75, risk_per_trade_pct=1.0))
    tm = TradeManager(TrailingConfig(initial_sl_points=3, activation_points=3, trail_gap_points=0.5))
    clock = MarketClock(MarketConfig())
    decision = DecisionEngine(risk, tm, clock, MockSelector())
    om = OrderManager(broker, retry_delay=0)
    engine = TradingEngine(
        feed=None, broker=broker, registry=registry, signal_engine=signal_engine,
        decision_engine=decision, risk=risk, trade_manager=tm, order_manager=om,
        clock=clock, state_store=store, signal_symbol="NIFTY", candle_interval=60,
    )
    return engine, risk, tm, store


def ts(minute, second=0):
    return datetime(2026, 6, 27, 10, minute, second, tzinfo=timezone.utc)


def nifty(price, minute, second=0):
    return Tick(symbol="NIFTY", ltp=price, cum_volume=1000, timestamp=ts(minute, second))


def option(price, minute):
    return Tick(symbol="NIFTYCE", ltp=price, cum_volume=0, timestamp=ts(minute))


def test_full_entry_trail_and_sl_exit():
    engine, risk, tm, store = build()

    async def go():
        await engine.start()
        assert engine.bot_state == BotState.RUNNING

        # two minutes of index ticks -> closes the 10:00 candle -> triggers entry
        await engine.process_tick(nifty(100, 0, 0))
        await engine.process_tick(nifty(101, 0, 30))
        await engine.process_tick(nifty(102, 1, 5))   # crosses into 10:01 -> candle closes

        assert tm.has_open_position
        assert tm.position.entry_price == 100
        assert tm.position.qty == 300
        assert tm.position.stop_loss == 97
        assert risk.trades_today == 1
        assert await store.load_position() is not None

        # option ticks trail the stop, then hit it
        await engine.process_tick(option(103, 2))
        assert tm.position.stop_loss == 102.5
        await engine.process_tick(option(105, 3))
        assert tm.position.stop_loss == 104.5
        await engine.process_tick(option(104, 4))     # 104 <= 104.5 -> stop hit -> exit

        assert not tm.has_open_position
        assert risk.realized_pnl_today == (104 - 100) * 300   # 1200
        assert await store.load_position() is None

    asyncio.run(go())


def test_stop_blocks_new_entries():
    engine, risk, tm, store = build()

    async def go():
        await engine.start()
        await engine.stop()                            # bot off
        await engine.process_tick(nifty(100, 0, 0))
        await engine.process_tick(nifty(101, 0, 30))
        await engine.process_tick(nifty(102, 1, 5))
        assert not tm.has_open_position                # nothing opened while stopped

    asyncio.run(go())


def test_restart_recovers_position_and_risk():
    # First engine opens a trade, then we simulate a crash by building a fresh
    # engine that shares the same state store and calls restore().
    engine, risk, tm, store = build()

    async def go():
        await engine.start()
        await engine.process_tick(nifty(100, 0, 0))
        await engine.process_tick(nifty(101, 0, 30))
        await engine.process_tick(nifty(102, 1, 5))
        assert tm.has_open_position                    # trade is live + saved to store

        # --- crash & restart ---
        engine2, risk2, tm2, _ = build(store=store)
        await engine2.restore()

        assert engine2.bot_state == BotState.RUNNING
        assert tm2.has_open_position                   # position recovered
        assert tm2.position.entry_price == 100
        assert tm2.position.stop_loss == 97
        assert risk2.trades_today == 1                 # risk counters recovered

    asyncio.run(go())


def test_emergency_exit_flattens():
    engine, risk, tm, store = build()

    async def go():
        await engine.start()
        await engine.process_tick(nifty(100, 0, 0))
        await engine.process_tick(nifty(101, 0, 30))
        await engine.process_tick(nifty(102, 1, 5))
        assert tm.has_open_position

        await engine.emergency_exit_all(last_price=101)
        assert not tm.has_open_position
        assert engine.bot_state == BotState.STOPPED
        assert await store.load_position() is None

    asyncio.run(go())