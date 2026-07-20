"""Risk manager -- the gatekeeper that can veto any new trade.

It tracks the day's activity (trades taken, realized P&L, loss streak, last loss
time) and enforces every limit you asked for:

  * max_trades_per_day      -- stop opening after N trades
  * max_daily_loss          -- hard stop for the day once losses hit the cap
  * daily_profit_target     -- optional: bank the day once you're up enough
  * max_consecutive_losses  -- circuit breaker after a losing streak
  * revenge_trade_cooldown  -- forced wait after a loss (anti-revenge-trading)
  * position sizing         -- lots derived from risk-per-trade, capped by capital

All time-dependent checks take an explicit `now` so behaviour is deterministic
and testable. State lives in memory for now; Step 8 persists it to Redis so it
survives a restart mid-day.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import floor
from typing import Optional

from app.core.config import RiskConfig, settings


@dataclass
class RiskCheck:
    allowed: bool
    reason: str = ""


class RiskManager:
    def __init__(self, cfg: Optional[RiskConfig] = None) -> None:
        self.cfg = cfg or settings.risk
        self.reset_day()

    # --- daily lifecycle -------------------------------------------------
    def reset_day(self) -> None:
        self.trades_today = 0
        self.realized_pnl_today = 0.0
        self.consecutive_losses = 0
        self.last_loss_time: Optional[datetime] = None
        self.halted = False
        self.halt_reason = ""

    # --- the gate --------------------------------------------------------
    def can_open_new_trade(self, now: datetime) -> RiskCheck:
        if self.halted:
            return RiskCheck(False, f"halted: {self.halt_reason}")
        if self.trades_today >= self.cfg.max_trades_per_day:
            return RiskCheck(False, "max_trades_per_day reached")
        if self.realized_pnl_today <= -self.cfg.max_daily_loss:
            return RiskCheck(False, "max_daily_loss reached")
        if self.cfg.daily_profit_target > 0 and self.realized_pnl_today >= self.cfg.daily_profit_target:
            return RiskCheck(False, "daily_profit_target reached")
        if self.last_loss_time is not None:
            elapsed = (now - self.last_loss_time).total_seconds()
            if elapsed < self.cfg.revenge_trade_cooldown_sec:
                wait = int(self.cfg.revenge_trade_cooldown_sec - elapsed)
                return RiskCheck(False, f"revenge-trade cooldown ({wait}s left)")
        return RiskCheck(True)

    # --- bookkeeping -----------------------------------------------------
    def register_trade_opened(self) -> None:
        self.trades_today += 1

    def register_trade_closed(self, pnl: float, now: datetime) -> None:
        self.realized_pnl_today += pnl
        if pnl < 0:
            self.consecutive_losses += 1
            self.last_loss_time = now
        else:
            self.consecutive_losses = 0

        # trip circuit breakers
        if self.consecutive_losses >= self.cfg.max_consecutive_losses:
            self.halted = True
            self.halt_reason = "consecutive-loss circuit breaker"
        if self.realized_pnl_today <= -self.cfg.max_daily_loss:
            self.halted = True
            self.halt_reason = "daily loss limit"

    # --- position sizing -------------------------------------------------
    def position_size(self, entry_price: float, sl_points: float) -> int:
        """Return quantity (in units). If fixed_lots is set, use that (capped by what
        capital can afford); otherwise size by risk_per_trade_pct."""
        if entry_price <= 0:
            return 0
        lot = self.cfg.lot_size
        afford_lots = floor(self.cfg.capital / (entry_price * lot))   # margin cap

        # Manual override: you chose the number of lots.
        if self.cfg.fixed_lots and self.cfg.fixed_lots > 0:
            lots = max(0, min(self.cfg.fixed_lots, afford_lots))
            return lots * lot

        # Otherwise: risk-based sizing.
        if sl_points <= 0:
            return 0
        risk_amount = self.cfg.capital * self.cfg.risk_per_trade_pct / 100.0
        risk_lots = floor(risk_amount / (sl_points * lot))
        lots = max(0, min(risk_lots, afford_lots))
        return lots * lot

    # --- persistence (for restart recovery) ------------------------------
    def snapshot(self) -> dict:
        return {
            "trades_today": self.trades_today,
            "realized_pnl_today": self.realized_pnl_today,
            "consecutive_losses": self.consecutive_losses,
            "last_loss_time": self.last_loss_time.isoformat() if self.last_loss_time else None,
            "halted": self.halted,
            "halt_reason": self.halt_reason,
        }

    def restore(self, snap: dict) -> None:
        self.trades_today = snap.get("trades_today", 0)
        self.realized_pnl_today = snap.get("realized_pnl_today", 0.0)
        self.consecutive_losses = snap.get("consecutive_losses", 0)
        llt = snap.get("last_loss_time")
        self.last_loss_time = datetime.fromisoformat(llt) if llt else None
        self.halted = snap.get("halted", False)
        self.halt_reason = snap.get("halt_reason", "")