"""Behavioural tests for every indicator."""
from datetime import datetime, timedelta, timezone

from app.core.models import Candle
from app.indicators import EMA, RSI, VWAP, ATR, Supertrend, VolumeConfirmation

T0 = datetime(2026, 6, 27, 9, 20, tzinfo=timezone.utc)


def candle(o, h, l, c, v=1000, i=0):
    return Candle(symbol="NIFTY", interval_sec=60, open=o, high=h, low=l,
                  close=c, volume=v, start_time=T0 + timedelta(minutes=i),
                  complete=True)


def test_ema_constant_price_equals_price():
    ema = EMA(5)
    for i in range(10):
        ema.update(candle(100, 100, 100, 100, i=i))
    assert abs(ema.value - 100) < 1e-9
    assert ema.ready


def test_ema_known_value():
    # closes 1..5 into EMA(3): seed=1, k=0.5 -> 1,2,3,4 ... check last
    ema = EMA(3)
    for n, close in enumerate([1, 2, 3, 4, 5]):
        ema.update(candle(close, close, close, close, i=n))
    # 1 -> 1.5 -> 2.25 -> 3.125 -> 4.0625
    assert abs(ema.value - 4.0625) < 1e-9


def test_rsi_strong_uptrend_near_100():
    rsi = RSI(14)
    for n in range(20):
        price = 100 + n          # strictly rising
        rsi.update(candle(price, price, price, price, i=n))
    assert rsi.value > 95


def test_rsi_strong_downtrend_near_0():
    rsi = RSI(14)
    for n in range(20):
        price = 100 - n          # strictly falling
        rsi.update(candle(price, price, price, price, i=n))
    assert rsi.value < 5


def test_vwap_basic():
    vwap = VWAP()
    vwap.update(candle(10, 10, 10, 10, v=100, i=0))   # typical 10, vol 100
    vwap.update(candle(20, 20, 20, 20, v=100, i=1))   # typical 20, vol 100
    # (10*100 + 20*100) / 200 = 15
    assert abs(vwap.value - 15) < 1e-9


def test_atr_ready_after_period():
    atr = ATR(5)
    for n in range(4):
        assert atr.update(candle(100, 105, 95, 100, i=n)) is None
    assert atr.update(candle(100, 105, 95, 100, i=4)) is not None
    assert atr.ready


def test_supertrend_flips_to_bullish_on_uptrend():
    st = Supertrend(period=5, multiplier=2.0)
    # build a clear rally
    for n in range(30):
        base = 100 + n * 2
        st.update(candle(base, base + 1, base - 1, base + 0.8, i=n))
    assert st.ready
    assert st.direction == "bullish"


def test_supertrend_flips_to_bearish_on_downtrend():
    st = Supertrend(period=5, multiplier=2.0)
    for n in range(30):
        base = 200 - n * 2
        st.update(candle(base, base + 1, base - 1, base - 0.8, i=n))
    assert st.direction == "bearish"


def test_volume_confirmation_spike():
    vc = VolumeConfirmation(period=5, multiplier=1.5)
    for n in range(5):
        vc.update(candle(100, 100, 100, 100, v=1000, i=n))   # baseline
    vc.update(candle(100, 100, 100, 100, v=3000, i=5))       # spike
    assert vc.confirmed is True
    assert vc.value >= 1.5