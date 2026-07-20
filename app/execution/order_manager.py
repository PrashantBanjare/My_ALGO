"""Order manager -- the safe path between a decision and the broker.

It wraps the broker with three guarantees you asked for:

  * NO DUPLICATE ORDERS: each Order.id is executed at most once. A second call
    with the same id returns the cached result and never hits the broker again.
    A lock also prevents two concurrent ticks from firing the same order twice.

  * PARTIAL FILLS: if the broker fills less than requested, the remainder is
    re-submitted (up to max_retries) and the fills are aggregated into one result
    with a volume-weighted average price.

  * RETRIES: transient broker errors / rejections are retried with a short delay
    before giving up.

It returns an ExecutionResult describing exactly what happened, which the engine
logs and uses to open the position in the trade manager.
"""
import asyncio
from dataclasses import dataclass, field
from typing import Dict, List
from uuid import uuid4

from app.broker.base import BrokerAdapter
from app.core.enums import OrderStatus
from app.core.models import Fill, Order


@dataclass
class ExecutionResult:
    order: Order
    filled_qty: int
    avg_price: float
    status: OrderStatus
    fills: List[Fill] = field(default_factory=list)
    note: str = ""

    @property
    def is_filled(self) -> bool:
        return self.status == OrderStatus.FILLED


class OrderManager:
    def __init__(self, broker: BrokerAdapter, max_retries: int = 3,
                 retry_delay: float = 0.5) -> None:
        self.broker = broker
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self._results: Dict[str, ExecutionResult] = {}   # idempotency cache
        self._lock = asyncio.Lock()

    async def execute(self, order: Order) -> ExecutionResult:
        async with self._lock:
            if order.id in self._results:                # already done -> don't re-send
                cached = self._results[order.id]
                return ExecutionResult(order, cached.filled_qty, cached.avg_price,
                                       cached.status, cached.fills, note="duplicate_ignored")
            result = await self._execute_with_retries(order)
            self._results[order.id] = result
            return result

    async def _execute_with_retries(self, order: Order) -> ExecutionResult:
        remaining = order.qty
        fills: List[Fill] = []
        attempt = 0

        while remaining > 0 and attempt <= self.max_retries:
            attempt += 1
            child = order.model_copy(update={"id": uuid4().hex, "qty": remaining})
            try:
                fill = await self.broker.place_order(child)
            except Exception:
                if attempt > self.max_retries:
                    break
                await asyncio.sleep(self.retry_delay)
                continue

            if fill.status == OrderStatus.REJECTED or fill.qty <= 0:
                if attempt > self.max_retries:
                    break
                await asyncio.sleep(self.retry_delay)
                continue

            fills.append(fill)
            remaining -= fill.qty                        # partial -> loop fills the rest

        total = sum(f.qty for f in fills)
        if total == 0:
            return ExecutionResult(order, 0, 0.0, OrderStatus.REJECTED, fills, "rejected")

        avg = sum(f.price * f.qty for f in fills) / total
        status = OrderStatus.FILLED if remaining <= 0 else OrderStatus.PARTIAL
        return ExecutionResult(order, total, round(avg, 2), status, fills)