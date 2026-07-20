"""Paper broker -- active now. No real money moves.

It fills orders against the latest tick price (fed in via update_price) plus a
configurable slippage, and tracks virtual net positions so get_positions() and
square_off_all() behave like a real broker. The prices and timing are real; only
the money is simulated -- which is exactly what you want for Phase 1.
"""
from typing import Dict, List, Optional

from app.broker.base import BrokerAdapter
from app.core.enums import OrderStatus, Side
from app.core.models import Fill, Order


class PaperBroker(BrokerAdapter):
    def __init__(self, slippage_pct: float = 0.0) -> None:
        self.slippage_pct = slippage_pct
        self._prices: Dict[str, float] = {}
        self._positions: Dict[str, dict] = {}   # symbol -> {qty, avg_price, option_type}

    # the engine calls this on every tick so fills use a realistic price
    def update_price(self, symbol: str, ltp: float) -> None:
        self._prices[symbol] = ltp

    async def place_order(self, order: Order) -> Fill:
        price = self._prices.get(order.symbol)
        if price is None:                    # we have no market price -> can't fill
            return Fill(order_id=order.id, price=0.0, qty=0, status=OrderStatus.REJECTED)

        slip = price * self.slippage_pct / 100.0
        fill_price = price + slip if order.side == Side.BUY else max(0.0, price - slip)
        self._apply(order, fill_price)
        return Fill(order_id=order.id, price=round(fill_price, 2),
                    qty=order.qty, status=OrderStatus.FILLED)

    def _apply(self, order: Order, price: float) -> None:
        signed = order.qty if order.side == Side.BUY else -order.qty
        pos = self._positions.get(order.symbol)
        if pos is None:
            self._positions[order.symbol] = {
                "qty": signed, "avg_price": price, "option_type": order.option_type,
            }
            return
        new_qty = pos["qty"] + signed
        if new_qty == 0:
            del self._positions[order.symbol]
        else:
            if (pos["qty"] > 0) == (signed > 0):     # adding to same side -> blend avg
                pos["avg_price"] = (pos["avg_price"] * pos["qty"] + price * signed) / new_qty
            pos["qty"] = new_qty

    async def cancel_order(self, order_id: str) -> None:
        return None                          # market orders fill instantly; nothing to cancel

    async def get_positions(self) -> List[dict]:
        return [{"symbol": s, **p} for s, p in self._positions.items()]

    async def square_off_all(self) -> List[Fill]:
        fills: List[Fill] = []
        for symbol, pos in list(self._positions.items()):
            price = self._prices.get(symbol, pos["avg_price"])
            qty = abs(pos["qty"])
            fills.append(Fill(order_id=f"sqoff_{symbol}", price=round(price, 2),
                              qty=qty, status=OrderStatus.FILLED))
            del self._positions[symbol]
        return fills