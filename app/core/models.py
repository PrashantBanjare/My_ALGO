"""Domain models -- the objects that travel along every arrow in the pipeline.

These are deliberately plain data containers (pydantic). They carry no behaviour
that depends on paper-vs-live, so the exact same Tick/Candle/Signal/Order/Position
objects are used in backtest, paper and live.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.enums import (
    OptionType,
    OrderStatus,
    OrderType,
    PositionStatus,
    Side,
    SignalDirection,
)


class Tick(BaseModel):
    """A single market data update from the broker websocket."""
    symbol: str
    ltp: float                       # last traded price
    cum_volume: int = 0              # cumulative traded volume for the day
    timestamp: datetime


class Candle(BaseModel):
    """An OHLCV bar. `complete=False` while still forming."""
    symbol: str
    interval_sec: int
    open: float
    high: float
    low: float
    close: float
    volume: int                      # volume traded *within this candle*
    start_time: datetime
    complete: bool = False


class Signal(BaseModel):
    """One strategy's (or the ML model's) opinion for the current bar."""
    source: str                      # e.g. "ema_cross", "ml_model"
    direction: SignalDirection
    confidence: float = 1.0          # 0..1
    timestamp: datetime
    meta: dict = Field(default_factory=dict)


class Order(BaseModel):
    """An instruction to the broker. id is generated client-side for idempotency."""
    id: str = Field(default_factory=lambda: uuid4().hex)
    symbol: str
    option_type: OptionType
    side: Side
    qty: int                         # in units (lot_size * lots)
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    algo_id: str = "PERSONAL"        # tag for SEBI Algo-ID on live orders
    status: OrderStatus = OrderStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.now)


class Fill(BaseModel):
    """The broker's response: how much actually got executed and at what price."""
    order_id: str
    price: float
    qty: int                         # filled qty (may be < order qty -> partial)
    status: OrderStatus
    timestamp: datetime = Field(default_factory=datetime.now)

    @property
    def is_complete(self) -> bool:
        return self.status == OrderStatus.FILLED


class Position(BaseModel):
    """An open (or closed) options position with its live trailing stop-loss."""
    symbol: str
    option_type: OptionType
    side: Side                       # for option BUYING this is BUY
    qty: int
    entry_price: float
    entry_time: datetime
    ltp: float                       # latest mark price
    stop_loss: float                 # current trailing SL level
    highest_price: float             # peak seen since entry (drives trailing)
    status: PositionStatus = PositionStatus.OPEN
    exit_price: Optional[float] = None
    exit_time: Optional[datetime] = None

    @property
    def unrealized_pnl(self) -> float:
        return (self.ltp - self.entry_price) * self.qty

    @property
    def realized_pnl(self) -> float:
        if self.exit_price is None:
            return 0.0
        return (self.exit_price - self.entry_price) * self.qty