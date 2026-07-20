"""Transaction cost & slippage model.

Two effects make backtests realistic (and stop you from believing a fantasy
equity curve):

  * SLIPPAGE -- you never fill exactly at the quoted price. Buys fill a touch
    higher, sells a touch lower. Applied to the fill price.
  * CHARGES  -- brokerage + a lumped percentage approximating STT, exchange txn,
    GST, SEBI and stamp duty on turnover. Subtracted as rupees per round-trip.

All values are configurable and the defaults are rough -- plug in your broker's
actual numbers before trusting any result.
"""
from dataclasses import dataclass


@dataclass
class CostModel:
    slippage_pct: float = 0.05       # per side, % of price
    brokerage_per_order: float = 20.0  # rupees per order (entry and exit each)
    tax_pct: float = 0.05            # lumped taxes/charges as % of turnover (entry+exit value)

    def fill_buy(self, price: float) -> float:
        return price * (1 + self.slippage_pct / 100)

    def fill_sell(self, price: float) -> float:
        return price * (1 - self.slippage_pct / 100)

    def charges(self, entry_value: float, exit_value: float) -> float:
        brokerage = self.brokerage_per_order * 2          # entry + exit
        taxes = (entry_value + exit_value) * self.tax_pct / 100
        return brokerage + taxes