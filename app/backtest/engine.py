"""Backtest engine -- replays historical candles through the SAME components the
live bot uses: the strategy registry, the signal engine, the risk manager's
position sizing/limits, and the exact trailing-SL functions from trade_manager.
What worked here is what runs live.

Long-only, because the live system always BUYS options. Feed it the premium
candles of the option you'd trade (run twice for CE and PE), or the index as a
directional proxy.

INTRABAR EXIT ASSUMPTIONS (documented so results are interpretable):
  * Entry fills at the NEXT bar's open after a signal (no same-bar lookahead).
  * Each bar, the existing stop is checked against the bar's LOW first; if broken,
    we exit at the stop. Otherwise we trail the stop up using the bar's HIGH, and
    if the bar then CLOSES below the trailed stop we exit at the stop.
  * Positions are squared off at end of day and at end of data (intraday only).
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from app.core.enums import ExitReason, OptionType, Side, SignalDirection
from app.core.config import RiskConfig, TrailingConfig
from app.core.models import Candle, Position
from app.engine.risk_manager import RiskManager
from app.engine.signal_engine import SignalEngine
from app.engine.trade_manager import update_trailing_sl
from app.backtest.cost_model import CostModel


@dataclass
class BacktestTrade:
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    qty: int
    gross_pnl: float
    cost: float
    net_pnl: float
    reason: str


@dataclass
class BacktestResult:
    trades: List[BacktestTrade] = field(default_factory=list)


class BacktestEngine:
    def __init__(self, registry, signal_engine: SignalEngine,
                 trailing: Optional[TrailingConfig] = None,
                 risk: Optional[RiskConfig] = None,
                 cost: Optional[CostModel] = None,
                 symbol: str = "BACKTEST") -> None:
        self.registry = registry
        self.signal_engine = signal_engine
        self.trailing = trailing or TrailingConfig()
        self.risk = RiskManager(risk or RiskConfig())
        self.cost = cost or CostModel()
        self.symbol = symbol

    def run(self, candles: List[Candle]) -> BacktestResult:
        result = BacktestResult()
        state = "FLAT"               
        position: Optional[Position] = None
        day = None

        for candle in candles:
            signals = self.registry.update(candle)
            combined = self.signal_engine.evaluate(signals, candle)
            d = candle.start_time.date()
            if day is None:
                day = d
            elif d != day:
                if state == "IN_POSITION":
                    self._close(result, position, self.cost.fill_sell(candle.open),
                                candle.start_time, ExitReason.SQUARE_OFF)
                    position, state = None, "FLAT"
                self.risk.reset_day()
                day = d

            if state == "PENDING":
                entry = self.cost.fill_buy(candle.open)
                qty = self.risk.position_size(entry, self.trailing.initial_sl_points)
                if qty > 0:
                    position = Position(
                        symbol=self.symbol, option_type=OptionType.CE,
                        side=Side.BUY,
                        qty=qty, entry_price=entry, entry_time=candle.start_time,
                        ltp=entry, stop_loss=entry - self.trailing.initial_sl_points,
                        highest_price=entry,
                    )
                    self.risk.register_trade_opened()
                    state = "IN_POSITION"
                else:
                    state = "FLAT"
                continue                      # no management on the entry bar

            if state == "IN_POSITION":
                exit_price, reason = self._manage(position, candle)
                if exit_price is not None:
                    self._close(result, position, exit_price, candle.start_time, reason)
                    position, state = None, "FLAT"
                    continue

            if state == "FLAT" and combined is not None \
                    and combined.direction == SignalDirection.BULLISH \
                    and self.risk.can_open_new_trade(candle.start_time).allowed:
                state = "PENDING"

        # square off anything still open at end of data
        if state == "IN_POSITION" and candles:
            self._close(result, position, self.cost.fill_sell(candles[-1].close),
                        candles[-1].start_time, ExitReason.SQUARE_OFF)

        return result

    # --- intrabar trailing/exit ------------------------------------------
    def _manage(self, pos: Position, candle: Candle):
        if candle.low <= pos.stop_loss:                      # stop broken on the way down
            return self.cost.fill_sell(pos.stop_loss), ExitReason.SL_HIT
        update_trailing_sl(pos, candle.high, self.trailing)  # trail up using the high
        if candle.close <= pos.stop_loss:                    # closed back below the trailed stop
            return self.cost.fill_sell(pos.stop_loss), ExitReason.SL_HIT
        pos.ltp = candle.close
        return None, None

    def _close(self, result: BacktestResult, pos: Position, exit_price: float,
               exit_time: datetime, reason: ExitReason) -> None:
        gross = (exit_price - pos.entry_price) * pos.qty
        cost = self.cost.charges(pos.entry_price * pos.qty, exit_price * pos.qty)
        net = gross - cost
        self.risk.register_trade_closed(net, exit_time)
        result.trades.append(BacktestTrade(
            entry_time=pos.entry_time, exit_time=exit_time,
            entry_price=round(pos.entry_price, 2), exit_price=round(exit_price, 2),
            qty=pos.qty, gross_pnl=round(gross, 2), cost=round(cost, 2),
            net_pnl=round(net, 2), reason=reason.value,
        ))