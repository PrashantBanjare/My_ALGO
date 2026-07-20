"""Tests for the paper broker and the get_broker factory."""
import asyncio

import pytest

from app.broker import get_broker, PaperBroker
from app.broker.live import LiveBroker
from app.core.config import settings
from app.core.enums import Mode, OptionType, OrderStatus, OrderType, Side
from app.core.models import Order


def order(side=Side.BUY, qty=75, symbol="NIFTY24500CE"):
    return Order(symbol=symbol, option_type=OptionType.CE, side=side,
                 qty=qty, order_type=OrderType.MARKET)


def test_fill_with_slippage_on_buy():
    b = PaperBroker(slippage_pct=1.0)
    b.update_price("NIFTY24500CE", 100.0)
    fill = asyncio.run(b.place_order(order()))
    assert fill.status == OrderStatus.FILLED
    assert fill.price == 101.0          # 100 + 1% slippage against us on a buy
    assert fill.qty == 75


def test_reject_when_no_price_known():
    b = PaperBroker()
    fill = asyncio.run(b.place_order(order()))
    assert fill.status == OrderStatus.REJECTED


def test_position_tracked_and_squared_off():
    b = PaperBroker()
    b.update_price("NIFTY24500CE", 100.0)
    asyncio.run(b.place_order(order(qty=75)))
    positions = asyncio.run(b.get_positions())
    assert positions[0]["symbol"] == "NIFTY24500CE"
    assert positions[0]["qty"] == 75

    fills = asyncio.run(b.square_off_all())
    assert fills and fills[0].qty == 75
    assert asyncio.run(b.get_positions()) == []


def test_factory_returns_paper_in_paper_mode():
    assert isinstance(get_broker(), PaperBroker)


def test_factory_refuses_live_mode():
    original = settings.mode
    settings.mode = Mode.LIVE
    try:
        with pytest.raises(RuntimeError):
            get_broker()
    finally:
        settings.mode = original


def test_live_broker_is_sealed():
    lb = LiveBroker()
    with pytest.raises(RuntimeError):
        asyncio.run(lb.place_order(order()))