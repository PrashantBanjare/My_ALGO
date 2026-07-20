"""Trade manager -- owns the open position and trails its stop-loss.

THE TRAILING RULE (matches your spec exactly):

    entry = 100, initial_sl_points = 3      -> SL starts at 97
    once profit >= activation_points (3)    -> trailing turns on
    then SL = peak_price - trail_gap_points -> 103 gives 102.5, 105 gives 104.5
    SL only ever ratchets UP, never down    -> locked gains can't be given back

WHY THE SAME CODE WORKS FOR CE AND PE:
We are *buying* the option (long CE or long PE). In both cases profit = the
option's own price going up. So we trail on the option's LTP and the direction of
the underlying (Nifty up vs down) is irrelevant here -- the CE/PE choice was
already made at entry. One trailing function, both instruments.

The manager only *decides* to exit; the order manager (Step 7) does the actual
sell. This keeps the trailing logic pure and unit-testable.
"""
from datetime import datetime
from typing import Optional

from app.core.config import TrailingConfig, settings
from app.core.enums import ExitReason, OptionType, PositionStatus, Side
from app.core.models import Position


def update_trailing_sl(position: Position, ltp: float, cfg: TrailingConfig) -> None:
    """Mutates position.ltp, .highest_price and .stop_loss in place."""
    position.ltp = ltp
    if ltp > position.highest_price:
        position.highest_price = ltp

    profit = position.highest_price - position.entry_price
    if profit >= cfg.activation_points:
        new_sl = position.highest_price - cfg.trail_gap_points
        if new_sl > position.stop_loss:        # ratchet: never lower the stop
            position.stop_loss = new_sl


def is_sl_hit(position: Position, ltp: float) -> bool:
    return ltp <= position.stop_loss


class TradeManager:
    """Manages a single active intraday position at a time."""

    def __init__(self, cfg: Optional[TrailingConfig] = None) -> None:
        self.cfg = cfg or settings.trailing
        self.position: Optional[Position] = None

    def open(self, symbol: str, option_type: OptionType, entry_price: float,
             qty: int, entry_time: Optional[datetime] = None) -> Position:
        entry_time = entry_time or datetime.now()
        self.position = Position(
            symbol=symbol,
            option_type=option_type,
            side=Side.BUY,                       # we buy options
            qty=qty,
            entry_price=entry_price,
            entry_time=entry_time,
            ltp=entry_price,
            stop_loss=entry_price - self.cfg.initial_sl_points,
            highest_price=entry_price,
            status=PositionStatus.OPEN,
        )
        return self.position

    def on_tick(self, ltp: float) -> Optional[ExitReason]:
        """Update trailing SL and report an exit reason if the stop is hit."""
        if self.position is None or self.position.status != PositionStatus.OPEN:
            return None
        update_trailing_sl(self.position, ltp, self.cfg)
        if is_sl_hit(self.position, ltp):
            return ExitReason.SL_HIT
        return None

    def close(self, exit_price: float, reason: ExitReason,
              exit_time: Optional[datetime] = None) -> Position:
        pos = self.position
        pos.status = PositionStatus.CLOSED
        pos.exit_price = exit_price
        pos.exit_time = exit_time or datetime.now()
        pos.ltp = exit_price
        return pos

    @property
    def has_open_position(self) -> bool:
        return self.position is not None and self.position.status == PositionStatus.OPEN