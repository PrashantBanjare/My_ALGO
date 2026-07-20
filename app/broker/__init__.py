"""Broker factory. Defaults to paper and refuses live unless you explicitly opt in.

There is no code path from PAPER mode to a real order: this factory returns the
PaperBroker, and even in LIVE mode the LiveBroker is itself sealed.
"""
from app.broker.base import BrokerAdapter
from app.broker.paper import PaperBroker
from app.core.config import settings
from app.core.enums import Mode


def get_broker() -> BrokerAdapter:
    if settings.mode == Mode.LIVE:
        # Reaching here means you set mode=LIVE on purpose. Even then, LiveBroker
        # is sealed (see app/broker/live.py) -- this is the third lock.
        raise RuntimeError(
            "LIVE mode selected. Enable LiveBroker intentionally in app/broker/live.py "
            "and return it here once you are ready."
        )
    return PaperBroker()


__all__ = ["BrokerAdapter", "PaperBroker", "get_broker"]