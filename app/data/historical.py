"""Load historical candles for backtesting.

Accepts a CSV with columns: timestamp,open,high,low,close,volume
(timestamp ISO-8601). Also a records loader for in-memory data. The output is a
list of the same Candle objects the whole system uses.
"""
import csv
from datetime import datetime
from typing import List

from app.core.config import settings
from app.core.models import Candle


def load_candles_from_records(records: list, symbol: str = "NIFTY",
                              interval_sec: int = 60) -> List[Candle]:
    candles = []
    for r in records:
        candles.append(Candle(
            symbol=symbol, interval_sec=interval_sec,
            open=float(r["open"]), high=float(r["high"]),
            low=float(r["low"]), close=float(r["close"]),
            volume=int(float(r.get("volume", 0))),
            start_time=r["timestamp"] if isinstance(r["timestamp"], datetime)
            else datetime.fromisoformat(str(r["timestamp"])),
            complete=True,
        ))
    return candles


def load_candles_from_csv(path: str, symbol: str = "NIFTY",
                          interval_sec: int = 60) -> List[Candle]:
    with open(path, newline="") as f:
        return load_candles_from_records(list(csv.DictReader(f)), symbol, interval_sec)