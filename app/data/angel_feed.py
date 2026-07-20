"""Angel One SmartAPI live market-data feed (implements MarketDataFeed).

Flow:
  connect()  -> log in with TOTP, open SmartWebSocketV2, subscribe to the Nifty
                index token (drives signal candles)
  stream()   -> async-yields Ticks as they arrive
  subscribe_option(token, symbol) -> the selector calls this to start receiving
                the ATM option's premium ticks (for fills + trailing)

The SDK is callback/thread based, so incoming ticks are pushed onto an asyncio
queue via call_soon_threadsafe and the async generator drains that queue. The
network bits import the SDK lazily, so the project imports and tests run even
without smartapi-python / pyotp installed.

Prereqs to run live:  pip install smartapi-python pyotp
Tick prices from Angel are in paise -> divided by 100.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import AsyncIterator, Dict, Optional

from app.core.models import Tick
from app.data.base import MarketDataFeed

logger = logging.getLogger("feed.angel")

EXCH_NSE = 1   # index
EXCH_NFO = 2   # options
MODE_QUOTE = 2  # includes volume (needed for candle volume)


class AngelOneFeed(MarketDataFeed):
    def __init__(self, api_key: str, client_code: str, pin: str, totp_secret: str,
                 signal_symbol: str = "NIFTY", index_token: str = "99926000") -> None:
        self.api_key = api_key
        self.client_code = client_code
        self.pin = pin
        self.totp_secret = totp_secret
        self.signal_symbol = signal_symbol
        self.index_token = index_token

        self.token_to_symbol: Dict[str, str] = {index_token: signal_symbol}
        self.prices: Dict[str, float] = {}
        self._queue: "asyncio.Queue[Tick]" = asyncio.Queue()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.sws = None
        self.smart = None
        self._connected = False

    # --- price cache (read by the selector & paper fills) ----------------
    def last_price(self, symbol: str) -> Optional[float]:
        return self.prices.get(symbol)

    # --- tick parsing (pure -> unit tested) ------------------------------
    def parse_tick(self, msg: dict) -> Tick:
        token = str(msg.get("token", ""))
        symbol = self.token_to_symbol.get(token, token)
        ltp = float(msg.get("last_traded_price", 0)) / 100.0
        vol = int(msg.get("volume_trade_for_the_day", 0) or 0)
        ts_ms = msg.get("exchange_timestamp")
        ts = (datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)
              if ts_ms else datetime.now(timezone.utc))
        return Tick(symbol=symbol, ltp=ltp, cum_volume=vol, timestamp=ts)

    def _on_data(self, wsapp, message) -> None:
        # called from the SDK thread -> hop back to the event loop thread
        try:
            tick = self.parse_tick(message)
            self.prices[tick.symbol] = tick.ltp
            if self._loop is not None:
                self._loop.call_soon_threadsafe(self._queue.put_nowait, tick)
        except Exception as e:
            logger.warning("bad tick: %s", e)

    # --- lifecycle -------------------------------------------------------
    async def connect(self) -> None:
        from SmartApi import SmartConnect
        from SmartApi.smartWebSocketV2 import SmartWebSocketV2
        import pyotp

        self._loop = asyncio.get_running_loop()
        self.smart = SmartConnect(api_key=self.api_key)
        totp = pyotp.TOTP(self.totp_secret).now()
        session = self.smart.generateSession(self.client_code, self.pin, totp)
        auth_token = session["data"]["jwtToken"]
        feed_token = self.smart.getfeedToken()

        self.sws = SmartWebSocketV2(auth_token, self.api_key, self.client_code, feed_token)
        self.sws.on_data = self._on_data
        self.sws.on_open = lambda wsapp: self.sws.subscribe(
            "nifty-algo", MODE_QUOTE, [{"exchangeType": EXCH_NSE, "tokens": [self.index_token]}])

        # the SDK's connect() blocks, so run it in a worker thread
        import threading
        threading.Thread(target=self.sws.connect, daemon=True).start()
        self._connected = True

    def subscribe_option(self, token: str, symbol: str) -> None:
        self.token_to_symbol[str(token)] = symbol
        if self.sws is not None:
            self.sws.subscribe("nifty-algo", MODE_QUOTE,
                               [{"exchangeType": EXCH_NFO, "tokens": [str(token)]}])

    async def stream(self) -> AsyncIterator[Tick]:
        while True:
            tick = await self._queue.get()
            yield tick

    async def disconnect(self) -> None:
        if self.sws is not None:
            try:
                self.sws.close_connection()
            except Exception:
                pass
        self._connected = False