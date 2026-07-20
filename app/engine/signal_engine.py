"""Signal engine -- turns many strategy votes into one decision.

Each strategy emitted a Signal (direction + confidence). This engine tallies them
as a *weighted vote*: sum the confidence on the bullish side vs the bearish side,
and the dominant side wins. The combined confidence is that side's share of the
total (0.5 = a coin-flip disagreement, 1.0 = unanimous), which is exactly the
number the risk layer will threshold on.

Gates before a decision is emitted:
  * min_votes      -- at least N strategies must agree (no lone-wolf trades)
  * min_confidence -- the agreement share must clear this bar
  * require_volume -- if on, the move must be volume-confirmed

The ML model (Step 9) plugs in as just one more weighted vote via `ml_signal`,
so it influences but never solely decides -- matching your "AI must work with the
rule-based engine" requirement.
"""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field
from datetime import datetime

from app.core.enums import SignalDirection
from app.core.models import Candle, Signal
from app.indicators.volume import VolumeConfirmation


class CombinedSignal(BaseModel):
    direction: SignalDirection
    confidence: float                       # dominant side's share, 0.5..1.0
    votes_for: int                          # how many sources agreed
    timestamp: datetime
    contributors: Dict[str, str] = Field(default_factory=dict)   # source -> direction
    volume_confirmed: bool = False


class SignalEngine:
    def __init__(self, weights: Optional[Dict[str, float]] = None,
                 min_confidence: float = 0.6, min_votes: int = 2,
                 require_volume: bool = False,
                 volume_period: int = 20, volume_multiplier: float = 1.5) -> None:
        self.weights = weights or {}
        self.min_confidence = min_confidence
        self.min_votes = min_votes
        self.require_volume = require_volume
        self._volume = VolumeConfirmation(volume_period, volume_multiplier)

    def _w(self, source: str) -> float:
        return self.weights.get(source, 1.0)

    def evaluate(self, signals: List[Signal], candle: Candle,
                 ml_signal: Optional[Signal] = None) -> Optional[CombinedSignal]:
        self._volume.update(candle)

        votes = list(signals)
        if ml_signal is not None:
            votes.append(ml_signal)
        if not votes:
            return None

        bull = sum(self._w(s.source) * s.confidence
                   for s in votes if s.direction == SignalDirection.BULLISH)
        bear = sum(self._w(s.source) * s.confidence
                   for s in votes if s.direction == SignalDirection.BEARISH)
        total = bull + bear
        if total == 0:
            return None

        if bull >= bear:
            direction, dominant = SignalDirection.BULLISH, bull
            agreeing = [s for s in votes if s.direction == SignalDirection.BULLISH]
        else:
            direction, dominant = SignalDirection.BEARISH, bear
            agreeing = [s for s in votes if s.direction == SignalDirection.BEARISH]

        confidence = dominant / total

        # --- gates -------------------------------------------------------
        if len(agreeing) < self.min_votes:
            return None
        if confidence < self.min_confidence:
            return None
        if self.require_volume and not self._volume.confirmed:
            return None

        return CombinedSignal(
            direction=direction,
            confidence=confidence,
            votes_for=len(agreeing),
            timestamp=candle.start_time,
            contributors={s.source: s.direction.value for s in votes},
            volume_confirmed=self._volume.confirmed,
        )