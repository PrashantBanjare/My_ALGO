"""ML inference -- ties the feature builder to the model and produces a prediction.

Per closed candle it builds features and asks the model for P(bullish). The result
is exposed two ways:
  * as a Signal (so it can be one vote in the ensemble), and
  * as prob_bullish (so the decision engine can apply the hard confidence threshold)

Returns None until indicators are warm or when there is no trained model -- in
which case the bot just trades on rules, exactly as 'ML optional' implies.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from app.core.enums import SignalDirection
from app.core.models import Candle, Signal
from app.ml.features import FeatureBuilder
from app.ml.model import MLModel


@dataclass
class MLPrediction:
    prob_bullish: float

    @property
    def direction(self) -> SignalDirection:
        return SignalDirection.BULLISH if self.prob_bullish >= 0.5 else SignalDirection.BEARISH

    @property
    def confidence(self) -> float:
        return max(self.prob_bullish, 1 - self.prob_bullish)

    def to_signal(self, ts: datetime) -> Signal:
        return Signal(source="ml_model", direction=self.direction,
                      confidence=self.confidence, timestamp=ts,
                      meta={"prob_bullish": round(self.prob_bullish, 4)})


class MLInference:
    def __init__(self, feature_builder: FeatureBuilder, model: Optional[MLModel]) -> None:
        self.fb = feature_builder
        self.model = model

    def update(self, candle: Candle) -> Optional[MLPrediction]:
        feats = self.fb.update(candle)
        if feats is None or self.model is None or not getattr(self.model, "trained", False):
            return None
        return MLPrediction(self.model.predict_proba(feats))