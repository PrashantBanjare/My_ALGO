"""Tests for the Angel One integration logic (no network/credentials needed)."""
from datetime import date, datetime, timezone

import pytest

from app.core.enums import OptionType, SignalDirection
from app.data.instruments import InstrumentMaster, parse_record
from app.data.angel_feed import AngelOneFeed
from app.data.angel_selector import AngelOneOptionSelector


def scrip(symbol, token, strike, expiry, name="NIFTY"):
    # strike in paise, like Angel's real file
    return {"token": token, "symbol": symbol, "name": name, "expiry": expiry,
            "strike": str(int(strike * 100)), "lotsize": "75",
            "instrumenttype": "OPTIDX", "exch_seg": "NFO"}


SAMPLE = [
    scrip("NIFTY31JUL2624500CE", "111", 24500, "31JUL2026"),
    scrip("NIFTY31JUL2624500PE", "112", 24500, "31JUL2026"),
    scrip("NIFTY31JUL2624550CE", "113", 24550, "31JUL2026"),
    scrip("NIFTY31JUL2624450PE", "114", 24450, "31JUL2026"),
    scrip("NIFTY07AUG2624500CE", "211", 24500, "07AUG2026"),   # later expiry
    {"token": "999", "symbol": "INFY-EQ", "name": "INFY", "expiry": "",
     "strike": "0", "lotsize": "1", "instrumenttype": "EQ", "exch_seg": "NSE"},
]
EXPIRY = date(2026, 7, 31)


def test_parse_record_strike_and_type():
    inst = parse_record(SAMPLE[0])
    assert inst.option_type == OptionType.CE
    assert inst.strike == 24500.0
    assert inst.expiry == date(2026, 7, 31)
    assert inst.lotsize == 75


def test_master_keeps_only_index_options():
    m = InstrumentMaster.load_from_records(SAMPLE)
    assert all(i.instrumenttype == "OPTIDX" for i in m.options)
    assert len(m.options) == 5            # the equity is excluded


def test_atm_strike_rounding():
    assert InstrumentMaster.atm_strike(24517) == 24500
    assert InstrumentMaster.atm_strike(24530) == 24550   # 20 away vs 30 away


def test_nearest_expiry_picks_earliest_future():
    m = InstrumentMaster.load_from_records(SAMPLE)
    exp = m.nearest_expiry("NIFTY", on=date(2026, 1, 1))
    assert exp == EXPIRY


def test_find_atm_ce_and_pe():
    m = InstrumentMaster.load_from_records(SAMPLE)
    ce = m.find_atm_option(24517, OptionType.CE, expiry=EXPIRY)
    pe = m.find_atm_option(24517, OptionType.PE, expiry=EXPIRY)
    assert ce.token == "111" and ce.symbol == "NIFTY31JUL2624500CE"
    assert pe.token == "112"


def test_find_with_otm_offset():
    m = InstrumentMaster.load_from_records(SAMPLE)
    # spot 24517 -> ATM 24500; +1 OTM CE = 24550
    ce = m.find_atm_option(24517, OptionType.CE, offset=1, expiry=EXPIRY)
    assert ce.strike == 24550 and ce.token == "113"
    # +1 OTM PE = 24450
    pe = m.find_atm_option(24517, OptionType.PE, offset=1, expiry=EXPIRY)
    assert pe.strike == 24450 and pe.token == "114"


def _feed():
    return AngelOneFeed(api_key="k", client_code="c", pin="p", totp_secret="s",
                        signal_symbol="NIFTY", index_token="99926000")


def test_tick_parse_converts_paise_and_token():
    f = _feed()
    f.token_to_symbol["111"] = "NIFTY31JUL2624500CE"
    msg = {"token": "111", "last_traded_price": 10450,        # paise -> 104.50
           "volume_trade_for_the_day": 3200,
           "exchange_timestamp": 1769500800000}
    tick = f.parse_tick(msg)
    assert tick.symbol == "NIFTY31JUL2624500CE"
    assert tick.ltp == 104.5
    assert tick.cum_volume == 3200


def test_index_tick_maps_to_signal_symbol():
    f = _feed()
    tick = f.parse_tick({"token": "99926000", "last_traded_price": 2451700})
    assert tick.symbol == "NIFTY" and tick.ltp == 24517.0


# --- selector with a fake feed (no network) -----------------------------

class FakeFeed:
    signal_symbol = "NIFTY"
    def __init__(self):
        self.prices = {"NIFTY": 24517.0}
        self.subscribed = []
        self.smart = None
    def last_price(self, sym):
        return self.prices.get(sym)
    def subscribe_option(self, token, symbol):
        self.subscribed.append((token, symbol))
        self.prices[symbol] = 102.5          # pretend premium starts streaming


def test_selector_picks_atm_ce_for_bullish():
    m = InstrumentMaster.load_from_records(SAMPLE)
    feed = FakeFeed()
    sel = AngelOneOptionSelector(m, feed, step=50, offset=0)
    symbol, opt, premium = sel.select(SignalDirection.BULLISH)
    assert opt == OptionType.CE
    assert symbol == "NIFTY31JUL2624500CE"
    assert premium == 102.5
    assert feed.subscribed and feed.subscribed[0][0] == "111"


def test_selector_picks_atm_pe_for_bearish():
    m = InstrumentMaster.load_from_records(SAMPLE)
    feed = FakeFeed()
    sel = AngelOneOptionSelector(m, feed, step=50, offset=0)
    symbol, opt, premium = sel.select(SignalDirection.BEARISH)
    assert opt == OptionType.PE and symbol == "NIFTY31JUL2624500PE"


def test_selector_raises_without_spot():
    m = InstrumentMaster.load_from_records(SAMPLE)
    feed = FakeFeed()
    feed.prices.pop("NIFTY")
    sel = AngelOneOptionSelector(m, feed)
    with pytest.raises(RuntimeError):
        sel.select(SignalDirection.BULLISH)