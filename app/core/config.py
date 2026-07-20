"""Central configuration. Nothing in the trading logic is hardcoded; every knob
lives here and is driven by environment variables / .env.

Secrets use repr=False so they never leak into logs or tracebacks.
mode defaults to PAPER so we can never go LIVE by forgetting a flag.
"""
from datetime import time

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.enums import Mode


class RiskConfig(BaseSettings):
    max_daily_loss: float = 5000.0           # rupees, hard stop for the day
    max_trades_per_day: int = 10
    risk_per_trade_pct: float = 1.0          # % of capital risked per trade
    max_consecutive_losses: int = 3          # circuit breaker trips after this
    revenge_trade_cooldown_sec: int = 300    # forced wait after a loss
    capital: float = 100000.0
    lot_size: int = 75                       # Nifty50 F&O lot size (verify current value)
    fixed_lots: int = 0                      # 0 = size by risk %; >0 = always this many lots
    daily_profit_target: float = 0.0         # rupees; 0 disables. Stop trading once hit.


class TrailingConfig(BaseSettings):
    initial_sl_points: float = 3.0           # entry 100 -> SL 97
    activation_points: float = 3.0           # start trailing once +3 in profit (price 103)
    trail_gap_points: float = 0.5            # then keep SL this far below the peak (102.5, 104.5)


class MarketConfig(BaseSettings):
    trade_start: time = time(9, 20)          # skip the opening auction noise
    trade_end: time = time(15, 5)            # last new entry
    square_off_time: time = time(15, 15)     # forced flat before close
    max_volatility_pct: float = 2.0          # skip if move too hot
    min_volatility_pct: float = 0.2          # skip if dead market
    candle_interval_sec: int = 60            # 1-minute candles


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_nested_delimiter="__")

    mode: Mode = Mode.PAPER
    ml_confidence_threshold: float = 0.75
    live_mode_password: str = Field(default="", repr=False)  # required to arm real-money mode

    database_url: str = "postgresql+asyncpg://algo:algo@localhost/algo"
    redis_url: str = "redis://localhost:6379/0"

    broker_api_key: str = Field(default="", repr=False)
    broker_api_secret: str = Field(default="", repr=False)
    angel_client_code: str = ""
    angel_pin: str = Field(default="", repr=False)
    angel_totp_secret: str = Field(default="", repr=False)
    angel_index_token: str = "99926000"      # NSE token for the Nifty 50 index
    telegram_bot_token: str = Field(default="", repr=False)
    telegram_chat_id: str = ""

    risk: RiskConfig = RiskConfig()
    trailing: TrailingConfig = TrailingConfig()
    market: MarketConfig = MarketConfig()


settings = Settings()