"""Repositories -- the save/read API over the database.

Keeps SQL out of the engine: the loop just calls trade_repo.save(position, reason)
and signal_repo.save(signal). Read helpers feed the dashboard and stats.
"""
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.enums import ExitReason
from app.core.models import Position, Signal
from app.state.db import SignalRow, TradeRow


class SignalRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save(self, signal: Signal) -> None:
        async with self._sf() as s:
            s.add(SignalRow(
                source=signal.source, direction=signal.direction.value,
                confidence=signal.confidence, ts=signal.timestamp, meta=signal.meta,
            ))
            await s.commit()


class TradeRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save(self, position: Position, exit_reason: Optional[ExitReason] = None) -> None:
        async with self._sf() as s:
            s.add(TradeRow(
                id=f"{position.symbol}-{position.entry_time.isoformat()}",
                symbol=position.symbol, option_type=position.option_type.value,
                side=position.side.value, qty=position.qty,
                entry_price=position.entry_price, entry_time=position.entry_time,
                exit_price=position.exit_price, exit_time=position.exit_time,
                stop_loss=position.stop_loss, highest_price=position.highest_price,
                realized_pnl=position.realized_pnl,
                exit_reason=exit_reason.value if exit_reason else None,
            ))
            await s.commit()

    async def list_trades(self, limit: int = 100) -> List[TradeRow]:
        async with self._sf() as s:
            rows = await s.execute(
                select(TradeRow).order_by(TradeRow.created_at.desc()).limit(limit)
            )
            return list(rows.scalars().all())

    async def total_realized_pnl(self) -> float:
        async with self._sf() as s:
            rows = await s.execute(select(TradeRow.realized_pnl))
            return float(sum(r for (r,) in rows.all()))