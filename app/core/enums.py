"""Shared vocabulary for the whole system.

Using enums everywhere means we never pass raw strings like "BUY" around and
typo them into silent bugs.
"""
from enum import Enum


class Mode(str, Enum):
    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"


class OptionType(str, Enum):
    CE = "CE"   # Call
    PE = "PE"   # Put


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class SignalDirection(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(str, Enum):
    PENDING = "pending"
    OPEN = "open"
    PARTIAL = "partial"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class PositionStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class BotState(str, Enum):
    STOPPED = "stopped"          # not opening new positions (manual off)
    RUNNING = "running"
    HALTED = "halted"            # circuit breaker / loss limit tripped
    SQUARING_OFF = "squaring_off"


class ExitReason(str, Enum):
    SL_HIT = "sl_hit"            # trailing stop-loss triggered
    TARGET = "target"           # per-trade take-profit (optional)
    SQUARE_OFF = "square_off"   # forced exit before market close
    MANUAL = "manual"           # emergency exit / manual close
    SIGNAL = "signal"           # opposite signal flipped us out