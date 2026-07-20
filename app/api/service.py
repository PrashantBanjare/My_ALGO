"""Composition root + dashboard snapshot.

build_services() wires the entire system together from config -- broker, strategy
registry, signal engine, risk, trade manager, order manager, clock, state store,
decision engine and the TradingEngine -- and hands back one container the API uses.
This is the single place the whole graph is assembled.

snapshot() produces the JSON the dashboard and websocket render.
"""
from dataclasses import dataclass
from typing import Optional

from app.broker import get_broker
from app.core.config import settings
from app.engine.decision import DecisionEngine
from app.engine.loop import TradingEngine
from app.engine.risk_manager import RiskManager
from app.engine.selectors import StaticOptionSelector
from app.engine.signal_engine import SignalEngine
from app.engine.trade_manager import TradeManager
from app.execution.order_manager import OrderManager
from app.scheduler.market_clock import MarketClock
from app.state.state_store import InMemoryStateStore
from app.strategies.registry import build_default_registry, load_enabled_map


@dataclass
class AppServices:
    engine: TradingEngine
    registry: object
    risk: RiskManager
    trade_manager: TradeManager
    state_store: object
    broker: object
    trade_repo: object = None
    signal_repo: object = None
    feed: object = None
    runner_task: object = None
    broker_mode: str = "paper"       # "paper" or "live" (real money armed)


def build_services(feed=None, state_store=None, trade_repo=None, signal_repo=None) -> AppServices:
    broker = get_broker()                              # PaperBroker unless LIVE (and LIVE is sealed)

    try:
        enabled_map = load_enabled_map("config/strategies.yaml")
    except Exception:
        enabled_map = {}
    registry = build_default_registry(enabled_map)

    signal_engine = SignalEngine(min_votes=2, min_confidence=0.6)
    risk = RiskManager(settings.risk)
    trade_manager = TradeManager(settings.trailing)
    order_manager = OrderManager(broker)
    clock = MarketClock(settings.market)

    # price provider for the option selector: use the paper broker's last known price
    def price_provider(symbol: str) -> float:
        return getattr(broker, "_prices", {}).get(symbol, 100.0)

    selector = StaticOptionSelector(price_provider=price_provider)
    decision = DecisionEngine(risk, trade_manager, clock, selector)

    state_store = state_store or InMemoryStateStore()  # Redis in production, in-memory for paper

    # Telegram if configured, else console logging (so paper runs are never silent or broken)
    from app.alerts.base import ConsoleAlerts
    from app.alerts.telegram import TelegramAlerts
    alerts = TelegramAlerts() if (settings.telegram_bot_token and settings.telegram_chat_id) else ConsoleAlerts()

    # ML is optional: load a trained model if one exists, otherwise trade on rules alone
    ml = None
    import os
    model_path = "models/ml_model.npz"
    if os.path.exists(model_path):
        try:
            from app.ml.features import FeatureBuilder
            from app.ml.inference import MLInference
            from app.ml.model import LogisticRegressionModel
            ml = MLInference(FeatureBuilder(), LogisticRegressionModel.load(model_path))
        except Exception:
            ml = None

    engine = TradingEngine(
        feed=feed, broker=broker, registry=registry, signal_engine=signal_engine,
        decision_engine=decision, risk=risk, trade_manager=trade_manager,
        order_manager=order_manager, clock=clock, state_store=state_store,
        signal_symbol=settings.__dict__.get("signal_symbol", "NIFTY"),
        candle_interval=settings.market.candle_interval_sec,
        trade_repo=trade_repo, signal_repo=signal_repo, alerts=alerts, ml=ml,
    )

    return AppServices(
        engine=engine, registry=registry, risk=risk, trade_manager=trade_manager,
        state_store=state_store, broker=broker, trade_repo=trade_repo,
        signal_repo=signal_repo, feed=feed,
    )


def snapshot(s: AppServices) -> dict:
    tm = s.trade_manager
    pos = tm.position if tm.has_open_position else None
    unrealized = pos.unrealized_pnl if pos else 0.0

    live_price = None
    if s.feed is not None and hasattr(s.feed, "last_price"):
        try:
            live_price = s.feed.last_price(s.engine.signal_symbol)
        except Exception:
            live_price = None

    return {
        "bot_state": s.engine.bot_state.value,
        "broker_mode": s.broker_mode,                 # paper / live
        "feed_connected": s.feed is not None,
        "live_price": live_price,                     # current Nifty spot when a feed is running
        "has_position": tm.has_open_position,
        "position": pos.model_dump(mode="json") if pos else None,
        "unrealized_pnl": round(unrealized, 2),
        "realized_pnl_today": round(s.risk.realized_pnl_today, 2),
        "total_pnl_today": round(s.risk.realized_pnl_today + unrealized, 2),
        "trades_today": s.risk.trades_today,
        "consecutive_losses": s.risk.consecutive_losses,
        "halted": s.risk.halted,
        "halt_reason": s.risk.halt_reason,
        "max_daily_loss": s.risk.cfg.max_daily_loss,
        "max_trades_per_day": s.risk.cfg.max_trades_per_day,
        "daily_profit_target": s.risk.cfg.daily_profit_target,
        "fixed_lots": s.risk.cfg.fixed_lots,          # 0 = auto (risk %), >0 = manual
        "lot_size": s.risk.cfg.lot_size,
        "strategies": s.registry.status(),
    }


# --- runtime controls used by the API -----------------------------------

def set_lots(s: AppServices, lots: int) -> int:
    """Set the number of lots per trade. 0 = auto (size by risk %)."""
    s.risk.cfg.fixed_lots = max(0, int(lots))
    return s.risk.cfg.fixed_lots


def go_live(s: AppServices, password: str) -> tuple[bool, str]:
    """Arm real-money mode. Requires the correct live_mode_password.

    NOTE: even after this succeeds, real orders only fire if app/broker/live.py
    has been deliberately unsealed. Until then the (sealed) LiveBroker rejects
    every order -- a third, intentional safety lock.
    """
    if not settings.live_mode_password:
        return False, "No live_mode_password set in .env -- refusing to arm live mode."
    if password != settings.live_mode_password:
        return False, "Incorrect password."
    from app.broker.live import LiveBroker
    live = LiveBroker(api_key=settings.broker_api_key,
                      api_secret=settings.broker_api_secret)
    s.engine.set_broker(live)
    s.broker_mode = "live"
    return True, "LIVE mode armed. Real orders require unsealing app/broker/live.py."


def go_paper(s: AppServices) -> tuple[bool, str]:
    """Return to paper (fake money) mode."""
    from app.broker.paper import PaperBroker
    s.engine.set_broker(PaperBroker())
    s.broker_mode = "paper"
    return True, "Back to PAPER mode (fake money)."


async def connect_angel_feed(s: AppServices, strike_offset: int = 0, step: int = 50) -> tuple[bool, str]:
    """Build the Angel One live feed + ATM selector, wire them in, and start the
    engine loop as a background task. Returns (ok, message)."""
    import asyncio
    if s.feed is not None:
        return False, "A feed is already connected."
    try:
        from app.data.angel_feed import AngelOneFeed
        from app.data.angel_selector import AngelOneOptionSelector
        from app.data.instruments import InstrumentMaster
    except Exception as e:
        return False, f"Angel SDK not installed: {e}. Run: pip install smartapi-python pyotp"

    if not (settings.broker_api_key and settings.angel_client_code
            and settings.angel_pin and settings.angel_totp_secret):
        return False, "Angel credentials missing in .env (BROKER_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, ANGEL_TOTP_SECRET)."

    try:
        instruments = InstrumentMaster.load_from_url()
        feed = AngelOneFeed(
            api_key=settings.broker_api_key, client_code=settings.angel_client_code,
            pin=settings.angel_pin, totp_secret=settings.angel_totp_secret,
            signal_symbol="NIFTY", index_token=settings.angel_index_token,
        )
        selector = AngelOneOptionSelector(instruments, feed, step=step, offset=strike_offset)
        s.engine.feed = feed
        s.feed = feed
        s.engine.decision_engine.selector = selector
        s.runner_task = asyncio.create_task(s.engine.run())
        return True, "Angel feed connecting -- live Nifty ticks starting."
    except Exception as e:
        return False, f"Failed to connect: {e}"