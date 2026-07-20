"""ML model -- probability of a bullish move.

A dependency-light logistic regression in NumPy (standardize -> linear -> sigmoid),
trained by gradient descent. predict_proba returns P(bullish) in 0..1.

This is deliberately swappable: implement MLModel.predict_proba with scikit-learn,
xgboost, or a neural net later and nothing else in the system changes.
"""
from abc import ABC, abstractmethod
from typing import Sequence

import numpy as np


class MLModel(ABC):
    trained: bool = False

    @abstractmethod
    def predict_proba(self, features: Sequence[float]) -> float:
        """Return P(bullish) in [0, 1]."""


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


class LogisticRegressionModel(MLModel):
    def __init__(self) -> None:
        self.w = None
        self.b = 0.0
        self.mean = None
        self.std = None
        self.trained = False

    def fit(self, X, y, epochs: int = 800, lr: float = 0.1) -> "LogisticRegressionModel":
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        self.mean = X.mean(axis=0)
        self.std = X.std(axis=0) + 1e-9
        Xs = (X - self.mean) / self.std

        n, d = Xs.shape
        self.w = np.zeros(d)
        self.b = 0.0
        for _ in range(epochs):
            p = _sigmoid(Xs @ self.w + self.b)
            self.w -= lr * (Xs.T @ (p - y)) / n
            self.b -= lr * float((p - y).mean())
        self.trained = True
        return self

    def predict_proba(self, features: Sequence[float]) -> float:
        x = (np.asarray(features, dtype=float) - self.mean) / self.std
        return float(_sigmoid(x @ self.w + self.b))

    def save(self, path: str) -> None:
        np.savez(path, w=self.w, b=self.b, mean=self.mean, std=self.std)

    @classmethod
    def load(cls, path: str) -> "LogisticRegressionModel":
        d = np.load(path)
        m = cls()
        m.w, m.b, m.mean, m.std = d["w"], float(d["b"]), d["mean"], d["std"]
        m.trained = True
        return m