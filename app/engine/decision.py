"""Decision engine -- the final 'yes, place this order' authority.

It takes the aggregated CombinedSignal and runs it through every gate in order,
returning either a ready-to-send Order or a Decision explaining why it skipped
(the reason is logged so you can see exactly why the bot did or didn't trade).

This is the literal encoding of your example:

    bullish_probability = 82%
    IF prob > 75% (ml threshold)
    AND the rule engine agrees (CombinedSignal is bullish & confident)
    AND risk limits allow it
    AND we're in the trading window with acceptable volatility
    THEN buy CE     (bearish -> buy PE)

The AI never reaches the broker on its own: ml_confidence is just one more gate,
and the rule-based CombinedSignal must already point the same way.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Protocol, Tuple

from app.core.config import settings
from app.core.enums import OptionType, OrderType, Side, SignalDirection
from app.core.models import Order
from app.engine.risk_manager import RiskManager
from app.engine.signal_engine import CombinedSignal
from app.engine.trade_manager import TradeManager
from app.scheduler.market_clock import MarketClock


class OptionSelector(Protocol):
    """Resolves a direction into a concrete option to buy + its current price.

    The real implementation (Step 7) reads the option chain and picks the ATM (or
    configured) strike, then gets its live LTP. Tests use a simple mock.
    """
    def select(self, direction: SignalDirection) -> Tuple[str, OptionType, float]:
        ...


@dataclass
class Decision:
    order: Optional[Order]
    reason: str          # "" when an order is produced; otherwise the skip reason


class DecisionEngine:
    def __init__(self, risk: RiskManager, trade_manager: TradeManager,
                 clock: MarketClock, selector: OptionSelector) -> None:
        self.risk = risk
        self.trade_manager = trade_manager
        self.clock = clock
        self.selector = selector

    def evaluate(self, combined: Optional[CombinedSignal], now: datetime,
                 volatility_pct: Optional[float] = None,
                 ml_confidence: Optional[float] = None) -> Decision:

        # 1. market window / volatility / news
        ok, why = self.clock.can_enter(now, volatility_pct)
        if not ok:
            return Decision(None, why)

        # 2. is there even a signal?
        if combined is None:
            return Decision(None, "no_signal")

        # 3. one position at a time
        if self.trade_manager.has_open_position:
            return Decision(None, "position_already_open")

        # 4. risk limits (daily loss, max trades, circuit breaker, revenge cooldown)
        check = self.risk.can_open_new_trade(now)
        if not check.allowed:
            return Decision(None, check.reason)

        # 5. ML confidence threshold (only if an ML score was supplied)
        if ml_confidence is not None and ml_confidence < settings.ml_confidence_threshold:
            return Decision(None, f"ml_below_threshold ({ml_confidence:.2f})")

        # 6. resolve the option to buy + its price
        symbol, option_type, ltp = self.selector.select(combined.direction)

        # 7. size the position by risk
        qty = self.risk.position_size(entry_price=ltp,
                                      sl_points=settings.trailing.initial_sl_points)
        if qty <= 0:
            return Decision(None, "size_zero")

        order = Order(
            symbol=symbol,
            option_type=option_type,
            side=Side.BUY,             # buying the option
            qty=qty,
            order_type=OrderType.MARKET,
            limit_price=ltp,           # reference entry price (paper fills here; live ignores)
        )
        return Decision(order, "")