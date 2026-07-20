"""Angel One ATM option selector (implements OptionSelector).

When the decision engine wants to act, it asks select(direction). This:
  1. reads the live Nifty spot from the feed's price cache
  2. computes the ATM strike (nearest `step`, shifted by `offset` for ITM/OTM)
  3. looks up that CE/PE option's token + tradingsymbol for the nearest expiry
  4. makes sure the feed is subscribed to it (so its premium starts streaming)
  5. returns (tradingsymbol, option_type, premium)

offset: 0 = ATM, +1 = one strike OTM, -1 = one strike ITM (configurable).
If the option's premium hasn't streamed in yet, falls back to a REST LTP call.
"""
import logging
from typing import Tuple

from app.core.enums import OptionType, SignalDirection
from app.data.instruments import InstrumentMaster

logger = logging.getLogger("selector.angel")


class AngelOneOptionSelector:
    def __init__(self, instruments: InstrumentMaster, feed, name: str = "NIFTY",
                 step: int = 50, offset: int = 0) -> None:
        self.instruments = instruments
        self.feed = feed
        self.name = name
        self.step = step
        self.offset = offset

    def select(self, direction: SignalDirection) -> Tuple[str, OptionType, float]:
        opt_type = OptionType.CE if direction == SignalDirection.BULLISH else OptionType.PE
        spot = self.feed.last_price(self.feed.signal_symbol)
        if spot is None:
            raise RuntimeError("No spot price yet; cannot pick an ATM option.")

        inst = self.instruments.find_atm_option(
            spot=spot, option_type=opt_type, name=self.name,
            offset=self.offset, step=self.step)
        if inst is None:
            raise RuntimeError(f"No {opt_type.value} option found near spot {spot}")

        self.feed.subscribe_option(inst.token, inst.symbol)
        premium = self.feed.last_price(inst.symbol)
        if premium is None:
            premium = self._rest_ltp(inst)
        return inst.symbol, opt_type, premium

    def _rest_ltp(self, inst) -> float:
        """Fallback to a REST LTP call when the option hasn't streamed yet."""
        try:
            smart = getattr(self.feed, "smart", None)
            if smart is not None:
                data = smart.ltpData("NFO", inst.symbol, inst.token)
                return float(data["data"]["ltp"])
        except Exception as e:
            logger.warning("REST ltp failed (%s); using 0.0", e)
        return 0.0