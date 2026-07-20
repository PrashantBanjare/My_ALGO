"""The strategy registry.

This is your control panel for strategies. It holds every strategy, lets you
enable/disable each one by name at runtime (the dashboard will call enable/disable),
and on each closed candle runs all *enabled* strategies and returns their signals.

build_default_registry() wires up the standard set; enabled flags can be loaded
from config/strategies.yaml so you don't edit code to turn a strategy off.
"""
from pathlib import Path
from typing import Dict, List, Optional

from app.core.models import Candle, Signal
from app.strategies.base import Strategy
from app.strategies.ema_cross import EMACrossStrategy
from app.strategies.vwap_strategy import VWAPStrategy
from app.strategies.rsi_strategy import RSIStrategy
from app.strategies.supertrend_strategy import SupertrendStrategy
from app.strategies.price_action import PriceActionStrategy


class StrategyRegistry:
    def __init__(self) -> None:
        self._strategies: Dict[str, Strategy] = {}

    def register(self, strategy: Strategy) -> None:
        self._strategies[strategy.name] = strategy

    def enable(self, name: str) -> None:
        self._strategies[name].enabled = True

    def disable(self, name: str) -> None:
        self._strategies[name].enabled = False

    def status(self) -> Dict[str, bool]:
        return {name: s.enabled for name, s in self._strategies.items()}

    def update(self, candle: Candle) -> List[Signal]:
        """Run every enabled strategy on this candle; collect their signals."""
        signals: List[Signal] = []
        for strat in self._strategies.values():
            sig = strat.update(candle)   # update() already no-ops when disabled
            if sig is not None:
                signals.append(sig)
        return signals


def build_default_registry(enabled_map: Optional[Dict[str, bool]] = None) -> StrategyRegistry:
    """Create the standard set of strategies. `enabled_map` overrides defaults."""
    enabled_map = enabled_map or {}
    reg = StrategyRegistry()
    for strat in (
        EMACrossStrategy(),
        VWAPStrategy(),
        RSIStrategy(),
        SupertrendStrategy(),
        PriceActionStrategy(),
    ):
        strat.enabled = enabled_map.get(strat.name, strat.enabled)
        reg.register(strat)
    return reg


def load_enabled_map(path: str = "config/strategies.yaml") -> Dict[str, bool]:
    """Read on/off flags from YAML. Falls back to {} if the file is missing."""
    p = Path(path)
    if not p.exists():
        return {}
    import yaml  # local import so yaml is only needed if you use a config file
    data = yaml.safe_load(p.read_text()) or {}
    return {k: bool(v.get("enabled", True)) for k, v in data.get("strategies", {}).items()}