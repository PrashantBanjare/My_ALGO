"""Tests for the state store (restart recovery) and DB repositories (history)."""
import asyncio
from datetime import datetime, timezone

from app.core.enums import BotState, ExitReason, OptionType, PositionStatus, Side, SignalDirection
from app.core.models import Position, Signal
from app.state.state_store import InMemoryStateStore
from app.state.db import make_engine, make_session_factory, init_db
from app.state.repositories import SignalRepository, TradeRepository

T0 = datetime(2026, 6, 27, 10, 0, tzinfo=timezone.utc)


def a_position():
    return Position(symbol="NIFTYCE", option_type=OptionType.CE, side=Side.BUY,
                    qty=300, entry_price=100, entry_time=T0, ltp=104,
                    stop_loss=104.5, highest_price=105)


def test_state_store_round_trip():
    store = InMemoryStateStore()

    async def go():
        await store.set_bot_state(BotState.RUNNING)
        assert await store.get_bot_state() == BotState.RUNNING

        await store.save_position(a_position())
        loaded = await store.load_position()
        assert loaded.symbol == "NIFTYCE" and loaded.stop_loss == 104.5

        await store.save_risk({"trades_today": 2, "realized_pnl_today": 1200})
        assert (await store.load_risk())["trades_today"] == 2

        await store.clear_position()
        assert await store.load_position() is None

    asyncio.run(go())


def test_db_persists_signal_and_trade(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path}/algo.db"

    async def go():
        engine = make_engine(url)
        await init_db(engine)
        sf = make_session_factory(engine)

        sig_repo = SignalRepository(sf)
        await sig_repo.save(Signal(source="ema_cross", direction=SignalDirection.BULLISH,
                                   confidence=0.9, timestamp=T0))

        closed = a_position()
        closed.status = PositionStatus.CLOSED
        closed.exit_price = 104.5
        closed.exit_time = T0
        trade_repo = TradeRepository(sf)
        await trade_repo.save(closed, ExitReason.SL_HIT)

        trades = await trade_repo.list_trades()
        assert len(trades) == 1
        assert trades[0].exit_reason == "sl_hit"
        assert await trade_repo.total_realized_pnl() == (104.5 - 100) * 300

    asyncio.run(go())