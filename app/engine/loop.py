"""TradingEngine -- the async orchestrator that makes the bot a living system.

Per tick it does, in order:
  1. feed the latest price into the (paper) broker
  2. if a position is open, trail its stop-loss; exit if the stop is hit
  3. force a square-off once we pass the square_off_time
  4. only ticks for the signal symbol build candles; on a *closed* candle it runs
     strategies -> signal engine -> decision engine, and if everything passes,
     executes an entry and opens the position

Manual controls:
  * start()              -> begin opening new positions
  * stop()               -> stop opening NEW positions (keeps managing the open one)
  * emergency_exit_all() -> flatten everything immediately and stop

Restart safety:
  * restore() rebuilds bot state, the open position (with its live SL) and the
    day's risk counters from the state store, so a crash/redeploy mid-session
    doesn't lose the trade or reset the limits.

The signal symbol (e.g. the index/future) drives strategy candles; option ticks
drive fills and trailing of whatever option we hold -- matching how a real algo
subscribes to both the index and the option it trades.
"""
from datetime import datetime
from typing import Callable, Optional

from app.broker.base import BrokerAdapter
from app.broker.paper import PaperBroker
from app.core.enums import BotState, ExitReason, OrderType, Side, SignalDirection
from app.core.models import Candle, Order, Tick
from app.data.candles import CandleBuilder
from app.engine.decision import DecisionEngine
from app.engine.risk_manager import RiskManager
from app.engine.signal_engine import SignalEngine
from app.engine.trade_manager import TradeManager
from app.execution.order_manager import OrderManager
from app.scheduler.market_clock import MarketClock
from app.state.state_store import StateStore


class TradingEngine:
    def __init__(
        self,
        feed,
        broker: BrokerAdapter,
        registry,
        signal_engine: SignalEngine,
        decision_engine: DecisionEngine,
        risk: RiskManager,
        trade_manager: TradeManager,
        order_manager: OrderManager,
        clock: MarketClock,
        state_store: StateStore,
        signal_symbol: str = "NIFTY",
        candle_interval: int = 60,
        get_volatility: Optional[Callable[[Candle], float]] = None,
        trade_repo=None,
        signal_repo=None,
        alerts=None,
        ml=None,
    ) -> None:
        self.feed = feed
        self.broker = broker
        self.registry = registry
        self.signal_engine = signal_engine
        self.decision_engine = decision_engine
        self.risk = risk
        self.trade_manager = trade_manager
        self.order_manager = order_manager
        self.clock = clock
        self.state_store = state_store
        self.signal_symbol = signal_symbol
        self.candles = CandleBuilder(candle_interval)
        self.get_volatility = get_volatility
        self.trade_repo = trade_repo
        self.signal_repo = signal_repo
        self.alerts = alerts
        self.ml = ml

        self.bot_state = BotState.STOPPED
        self._day = None

    # --- manual controls -------------------------------------------------
    async def start(self) -> None:
        self.bot_state = BotState.RUNNING
        await self.state_store.set_bot_state(self.bot_state)

    async def stop(self) -> None:
        # Stops opening NEW positions; an open position keeps being managed/trailed.
        self.bot_state = BotState.STOPPED
        await self.state_store.set_bot_state(self.bot_state)

    async def emergency_exit_all(self, last_price: Optional[float] = None) -> None:
        self.bot_state = BotState.STOPPED
        await self.state_store.set_bot_state(self.bot_state)
        # flatten anything the broker still shows (belt and suspenders)
        try:
            await self.broker.square_off_all()
        except Exception:
            pass                       # sealed live broker raises; ignore for the flatten sweep
        if self.trade_manager.has_open_position:
            price = last_price if last_price is not None else self.trade_manager.position.ltp
            await self._exit(ExitReason.MANUAL, price, datetime.now())
        if self.alerts:
            await self.alerts.system("Emergency exit: all positions flattened, bot stopped.")

    def set_broker(self, broker: BrokerAdapter) -> None:
        """Swap the broker (paper <-> live) at runtime. Also repoints the order manager."""
        self.broker = broker
        self.order_manager.broker = broker

    # --- main loop -------------------------------------------------------
    async def run(self) -> None:
        await self.restore()
        await self.feed.connect()
        try:
            async for tick in self.feed.stream():
                await self.process_tick(tick)
        finally:
            await self.feed.disconnect()

    async def process_tick(self, tick: Tick) -> None:
        now = tick.timestamp
        self._maybe_reset_day(now)

        if isinstance(self.broker, PaperBroker):
            self.broker.update_price(tick.symbol, tick.ltp)

        # 1. manage an open position's trailing stop
        pos = self.trade_manager.position
        if self.trade_manager.has_open_position and pos.symbol == tick.symbol:
            reason = self.trade_manager.on_tick(tick.ltp)
            await self.state_store.save_position(pos)
            if reason is not None:
                await self._exit(reason, tick.ltp, now)
                return

        # 2. forced square-off near the close
        if self.trade_manager.has_open_position and self.clock.is_square_off_time(now):
            exit_price = self.trade_manager.position.ltp
            await self._exit(ExitReason.SQUARE_OFF, exit_price, now)
            return

        # 3. only the signal symbol drives the strategy pipeline
        if tick.symbol != self.signal_symbol:
            return
        candle = self.candles.on_tick(tick)
        if candle is not None:
            await self._on_candle(candle, now)

    # --- candle pipeline -------------------------------------------------
    async def _on_candle(self, candle: Candle, now: datetime) -> None:
        signals = self.registry.update(candle)
        if self.signal_repo:
            for s in signals:
                await self.signal_repo.save(s)

        # ML is advisory: it votes in the ensemble AND gates via a confidence threshold
        ml_pred = self.ml.update(candle) if self.ml else None
        ml_signal = ml_pred.to_signal(candle.start_time) if ml_pred else None
        combined = self.signal_engine.evaluate(signals, candle, ml_signal=ml_signal)

        if self.bot_state != BotState.RUNNING or self.trade_manager.has_open_position:
            return

        ml_conf = None
        if ml_pred is not None and combined is not None:
            ml_conf = (ml_pred.prob_bullish if combined.direction == SignalDirection.BULLISH
                       else 1 - ml_pred.prob_bullish)

        volatility = self.get_volatility(candle) if self.get_volatility else None
        decision = self.decision_engine.evaluate(combined, now, volatility_pct=volatility,
                                                  ml_confidence=ml_conf)
        if decision.order is None:
            return
        await self._enter(decision.order, now)

    async def _enter(self, order: Order, now: datetime) -> None:
        # paper: prime the broker with the quoted entry price so the fill is realistic
        if isinstance(self.broker, PaperBroker) and order.limit_price:
            self.broker.update_price(order.symbol, order.limit_price)

        result = await self.order_manager.execute(order)
        if not result.is_filled:
            if self.alerts:
                await self.alerts.system(f"Entry not filled: {result.status} ({result.note})")
            return

        pos = self.trade_manager.open(order.symbol, order.option_type,
                                      result.avg_price, result.filled_qty, now)
        self.risk.register_trade_opened()
        await self.state_store.save_position(pos)
        await self.state_store.save_risk(self.risk.snapshot())
        if self.alerts:
            await self.alerts.entry(pos)

    async def _exit(self, reason: ExitReason, price: float, now: datetime) -> None:
        pos = self.trade_manager.position
        if pos is None:
            return
        if isinstance(self.broker, PaperBroker):
            self.broker.update_price(pos.symbol, price)

        sell = Order(symbol=pos.symbol, option_type=pos.option_type, side=Side.SELL,
                     qty=pos.qty, order_type=OrderType.MARKET, limit_price=price)
        result = await self.order_manager.execute(sell)
        exit_price = result.avg_price if result.filled_qty else price

        closed = self.trade_manager.close(exit_price, reason, now)
        self.risk.register_trade_closed(closed.realized_pnl, now)

        await self.state_store.clear_position()
        await self.state_store.save_risk(self.risk.snapshot())
        if self.trade_repo:
            await self.trade_repo.save(closed, reason)
        if self.alerts:
            await self.alerts.exit(closed, reason)
            # notify on the day-ending conditions you asked for
            if self.risk.halted:
                await self.alerts.system(
                    f"Trading halted: {self.risk.halt_reason}. "
                    f"Realized today: {self.risk.realized_pnl_today:+.0f}")
            elif (self.risk.cfg.daily_profit_target > 0
                  and self.risk.realized_pnl_today >= self.risk.cfg.daily_profit_target):
                await self.alerts.system(
                    f"Daily profit target reached: {self.risk.realized_pnl_today:+.0f}")

    # --- housekeeping ----------------------------------------------------
    def _maybe_reset_day(self, now: datetime) -> None:
        d = now.date()
        if self._day is None:
            self._day = d
        elif d != self._day:
            self._day = d
            self.risk.reset_day()

    async def restore(self) -> None:
        state = await self.state_store.get_bot_state()
        if state is not None:
            self.bot_state = state
        pos = await self.state_store.load_position()
        if pos is not None:
            self.trade_manager.position = pos
        risk = await self.state_store.load_risk()
        if risk is not None:
            self.risk.restore(risk)