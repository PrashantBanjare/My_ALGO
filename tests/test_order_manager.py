"""Tests for the order manager: idempotency, partial fills, retries."""
import asyncio

from app.broker.base import BrokerAdapter
from app.core.enums import OptionType, OrderStatus, OrderType, Side
from app.core.models import Fill, Order
from app.execution.order_manager import OrderManager


def order(qty=150):
    return Order(symbol="NIFTY24500CE", option_type=OptionType.CE,
                 side=Side.BUY, qty=qty, order_type=OrderType.MARKET)


class CountingBroker(BrokerAdapter):
    """Fills fully at a fixed price; counts how many times it was called."""
    def __init__(self, price=100.0):
        self.price = price
        self.calls = 0

    async def place_order(self, o):
        self.calls += 1
        return Fill(order_id=o.id, price=self.price, qty=o.qty, status=OrderStatus.FILLED)

    async def cancel_order(self, oid): ...
    async def get_positions(self): return []
    async def square_off_all(self): return []


class PartialThenFull(BrokerAdapter):
    """Fills `chunk` units each call until the requested qty is satisfied."""
    def __init__(self, chunk=75, price=100.0):
        self.chunk, self.price, self.calls = chunk, price, 0

    async def place_order(self, o):
        self.calls += 1
        fill_qty = min(self.chunk, o.qty)
        return Fill(order_id=o.id, price=self.price, qty=fill_qty,
                    status=OrderStatus.PARTIAL if fill_qty < o.qty else OrderStatus.FILLED)

    async def cancel_order(self, oid): ...
    async def get_positions(self): return []
    async def square_off_all(self): return []


class FlakyBroker(BrokerAdapter):
    """Raises `fail_times` times, then fills fully."""
    def __init__(self, fail_times=2, price=100.0):
        self.fail_times, self.price, self.calls = fail_times, price, 0

    async def place_order(self, o):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("broker timeout")
        return Fill(order_id=o.id, price=self.price, qty=o.qty, status=OrderStatus.FILLED)

    async def cancel_order(self, oid): ...
    async def get_positions(self): return []
    async def square_off_all(self): return []


class RejectingBroker(BrokerAdapter):
    def __init__(self): self.calls = 0
    async def place_order(self, o):
        self.calls += 1
        return Fill(order_id=o.id, price=0.0, qty=0, status=OrderStatus.REJECTED)
    async def cancel_order(self, oid): ...
    async def get_positions(self): return []
    async def square_off_all(self): return []


def test_full_fill():
    b = CountingBroker()
    res = asyncio.run(OrderManager(b).execute(order(150)))
    assert res.status == OrderStatus.FILLED
    assert res.filled_qty == 150 and res.avg_price == 100.0
    assert b.calls == 1


def test_no_duplicate_orders():
    b = CountingBroker()
    om = OrderManager(b)
    o = order(75)
    asyncio.run(om.execute(o))
    second = asyncio.run(om.execute(o))           # same id again
    assert second.note == "duplicate_ignored"
    assert b.calls == 1                            # broker hit only once


def test_partial_fills_are_completed():
    b = PartialThenFull(chunk=75)
    res = asyncio.run(OrderManager(b, retry_delay=0).execute(order(150)))
    assert res.status == OrderStatus.FILLED
    assert res.filled_qty == 150
    assert b.calls == 2                            # 75 + 75


def test_retry_after_transient_error():
    b = FlakyBroker(fail_times=2)
    res = asyncio.run(OrderManager(b, max_retries=3, retry_delay=0).execute(order(75)))
    assert res.status == OrderStatus.FILLED
    assert b.calls == 3                            # 2 failures + 1 success


def test_all_rejected_returns_rejected():
    b = RejectingBroker()
    res = asyncio.run(OrderManager(b, max_retries=2, retry_delay=0).execute(order(75)))
    assert res.status == OrderStatus.REJECTED
    assert res.filled_qty == 0


def test_weighted_avg_price_on_partials():
    class TwoPrices(BrokerAdapter):
        def __init__(self): self.calls = 0
        async def place_order(self, o):
            self.calls += 1
            price = 100.0 if self.calls == 1 else 104.0
            return Fill(order_id=o.id, price=price, qty=75,
                        status=OrderStatus.PARTIAL if self.calls == 1 else OrderStatus.FILLED)
        async def cancel_order(self, oid): ...
        async def get_positions(self): return []
        async def square_off_all(self): return []

    res = asyncio.run(OrderManager(TwoPrices(), retry_delay=0).execute(order(150)))
    assert res.filled_qty == 150
    assert res.avg_price == 102.0                  # (100*75 + 104*75)/150