"""Train the probability model from historical candles.

Label = did price rise over the next `horizon` candles (1 = bullish). Features come
from the same FeatureBuilder used live, so training and inference see identical
inputs -- no train/serve skew.

    model = train_from_candles(candles, horizon=1)
    model.save("models/ml_model.npz")
"""
from typing import List, Tuple

from app.core.models import Candle
from app.ml.features import FeatureBuilder
from app.ml.model import LogisticRegressionModel


def build_training_data(candles: List[Candle], horizon: int = 1) -> Tuple[list, list]:
    fb = FeatureBuilder()
    closes = [c.close for c in candles]
    X: list = []
    y: list = []
    for i, c in enumerate(candles):
        feats = fb.update(c)                 # must run on every candle to stay in sync
        if feats is None:
            continue
        j = i + horizon
        if j < len(closes):
            X.append(feats)
            y.append(1 if closes[j] > c.close else 0)
    return X, y


def train_from_candles(candles: List[Candle], horizon: int = 1) -> LogisticRegressionModel:
    X, y = build_training_data(candles, horizon)
    if not X:
        raise ValueError("not enough candles to build a training set")
    return LogisticRegressionModel().fit(X, y)