"""Live broker -- SEALED. No real order can leave this file today.

Three independent locks stand between you and a real order:
  1. get_broker() in __init__.py refuses to return this class unless mode == LIVE.
  2. place_order() raises immediately (LOCK 1 below).
  3. the real broker SDK call is commented out (LOCK 2 below).

Going live later is a deliberate, visible edit here -- and it does NOT touch any
strategy, risk, or trailing-SL code, because all of that lives above this layer.

Wire your specific broker's SDK where indicated (Kite / SmartAPI / Fyers / Dhan /
Upstox). Remember to tag orders with your SEBI Algo-ID.
"""
from typing import List

from app.broker.base import BrokerAdapter
from app.core.models import Fill, Order


class LiveBroker(BrokerAdapter):
    def __init__(self, api_key: str = "", api_secret: str = "",
                 algo_id: str = "PERSONAL") -> None:
        self.api_key = api_key
        self.api_secret = api_secret
        self.algo_id = algo_id
        # self.client = SomeBrokerSDK(api_key=api_key, ...)   # init your SDK here

    async def place_order(self, order: Order) -> Fill:
        # LOCK 1 -- hard guard. Remove this single line ONLY when you are truly ready.
        raise RuntimeError("LIVE trading is disabled. Remove this guard to go live.")

        # LOCK 2 -- real order call, commented out until go-live:
        # resp = await self.client.place_order(
        #     variety="regular", exchange="NFO",
        #     tradingsymbol=order.symbol,
        #     transaction_type=order.side.value,        # BUY / SELL
        #     quantity=order.qty,
        #     order_type=order.order_type.value,        # MARKET / LIMIT
        #     price=order.limit_price or 0,
        #     product="MIS",                             # intraday
        #     tag=self.algo_id,                          # SEBI Algo-ID
        # )
        # return Fill(order_id=resp["order_id"], price=resp["average_price"],
        #             qty=resp["filled_quantity"], status=OrderStatus.FILLED)

    async def cancel_order(self, order_id: str) -> None:
        raise RuntimeError("LIVE trading is disabled.")

    async def get_positions(self) -> List[dict]:
        raise RuntimeError("LIVE trading is disabled.")

    async def square_off_all(self) -> List[Fill]:
        raise RuntimeError("LIVE trading is disabled.")