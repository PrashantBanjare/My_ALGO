"""Option selector (stub for now).

The DecisionEngine asks this 'which option do I buy, and at what price?'. The real
implementation reads the live option chain, picks the ATM (or configured offset)
strike for CE/PE, and returns its current LTP. That needs the live option feed, so
for now this returns configured symbols and a price from a pluggable provider --
replace `price_provider` with a real option-LTP lookup when you wire the feed.
"""
from typing import Callable, Tuple

from app.core.enums import OptionType, SignalDirection


class StaticOptionSelector:
    def __init__(self, ce_symbol: str = "NIFTY_ATM_CE", pe_symbol: str = "NIFTY_ATM_PE",
                 price_provider: Callable[[str], float] = lambda _s: 100.0) -> None:
        self.ce_symbol = ce_symbol
        self.pe_symbol = pe_symbol
        self.price_provider = price_provider

    def select(self, direction: SignalDirection) -> Tuple[str, OptionType, float]:
        if direction == SignalDirection.BULLISH:
            return self.ce_symbol, OptionType.CE, self.price_provider(self.ce_symbol)
        return self.pe_symbol, OptionType.PE, self.price_provider(self.pe_symbol)