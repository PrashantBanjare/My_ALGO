"""Tests for the ML layer and its advisory gate in the engine."""
import asyncio
from datetime import datetime, timedelta, timezone

import numpy as np

from app.core.models import Candle
from app.ml.features import FeatureBuilder, FEATURE_NAMES
from app.ml.model import LogisticRegressionModel
from app.ml.inference import MLInference, MLPrediction
from app.ml.train import train_from_candles

T0 = datetime(2026, 6, 27, 9, 20, tzinfo=timezone.utc)


def candle(o, h, l, c, v=1000, i=0):
    return Candle(symbol="NIFTY", interval_sec=60, open=o, high=h, low=l,
                  close=c, volume=v, start_time=T0 + timedelta(minutes=i), complete=True)


def test_logistic_learns_separable_data():
    # label 1 when first feature is positive
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 3))
    y = (X[:, 0] > 0).astype(int)
    m = LogisticRegressionModel().fit(X, y)
    assert m.predict_proba([2.0, 0.0, 0.0]) > 0.8
    assert m.predict_proba([-2.0, 0.0, 0.0]) < 0.2


def test_feature_builder_warms_up_then_emits_row():
    fb = FeatureBuilder()
    out = None
    for i in range(40):
        p = 100 + i * 0.5
        out = fb.update(candle(p, p + 0.5, p - 0.5, p, i=i))
    assert out is not None
    assert len(out) == len(FEATURE_NAMES)


def test_prediction_direction_and_confidence():
    bull = MLPrediction(prob_bullish=0.82)
    assert bull.direction.value == "bullish"
    assert abs(bull.confidence - 0.82) < 1e-9
    bear = MLPrediction(prob_bullish=0.30)
    assert bear.direction.value == "bearish"
    assert abs(bear.confidence - 0.70) < 1e-9


def test_train_and_save_load(tmp_path):
    candles = [candle(100 + i, 100 + i + 0.5, 100 + i - 0.5, 100 + i, i=i) for i in range(60)]
    model = train_from_candles(candles, horizon=1)
    assert model.trained
    path = f"{tmp_path}/m.npz"
    model.save(path)
    loaded = LogisticRegressionModel.load(path)
    feats = FeatureBuilder()
    row = None
    for c in candles:
        row = feats.update(c)
    assert 0.0 <= loaded.predict_proba(row) <= 1.0


def test_inference_returns_none_without_trained_model():
    inf = MLInference(FeatureBuilder(), model=None)
    for i in range(40):
        p = 100 + i
        assert inf.update(candle(p, p, p, p, i=i)) is None


# --- the important one: ML can VETO a trade the rules would otherwise take ---

class FixedML:
    """Stand-in inference that always returns a fixed probability."""
    def __init__(self, prob): self.prob = prob
    def update(self, candle): return MLPrediction(self.prob)


def _run_entry_flow(ml):
    from tests.test_engine_loop import build, nifty
    engine, risk, tm, store = build()
    engine.ml = ml

    async def go():
        await engine.start()
        await engine.process_tick(nifty(100, 0, 0))
        await engine.process_tick(nifty(101, 0, 30))
        await engine.process_tick(nifty(102, 1, 5))   # closed candle -> decision
    asyncio.run(go())
    return tm


def test_ml_low_confidence_blocks_trade():
    tm = _run_entry_flow(FixedML(0.40))               # below 0.75 threshold
    assert not tm.has_open_position                   # ML vetoed it


def test_ml_high_confidence_allows_trade():
    tm = _run_entry_flow(FixedML(0.90))               # above 0.75 threshold
    assert tm.has_open_position                       # ML agreed -> trade taken