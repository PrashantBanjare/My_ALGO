"""The execution swap point.

Every broker -- paper or live -- implements this identical interface, so the
order manager and engine never know or care which one is plugged in. Swapping
paper for live is literally swapping the object behind this ABC.
"""
from abc import ABC, abstractmethod
from typing import List

from app.core.models import Fill, Order


class BrokerAdapter(ABC):
    @abstractmethod
    async def place_order(self, order: Order) -> Fill:
        """Submit one order; return how much filled and at what price."""

    @abstractmethod
    async def cancel_order(self, order_id: str) -> None:
        """Cancel a resting order (no-op for instant market fills)."""

    @abstractmethod
    async def get_positions(self) -> List[dict]:
        """Current broker-side net positions (for reconciliation & emergency exit)."""

    @abstractmethod
    async def square_off_all(self) -> List[Fill]:
        """Flatten everything immediately. Powers the Emergency Exit button."""