"""Angel One instrument master + ATM strike resolution.

Angel publishes a master scrip file (one big JSON) listing every tradable
instrument with its numeric `token` (what you subscribe to on the websocket),
`symbol`, `name`, `expiry`, `strike`, `lotsize`, `instrumenttype` and `exch_seg`.
For index options the strike is in paise (24500.00 appears as 2450000), so we
divide by 100.

This module loads that file and answers the one question the selector needs:
"for this spot, which CE/PE option (token + tradingsymbol) is at-the-money?"
"""
from dataclasses import dataclass
from datetime import date, datetime
from typing import List, Optional

from app.core.enums import OptionType

SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"


@dataclass
class Instrument:
    token: str
    symbol: str            # tradingsymbol, e.g. NIFTY30JAN2524500CE
    name: str              # underlying, e.g. NIFTY
    expiry: Optional[date]
    strike: float          # in rupees (already divided by 100)
    lotsize: int
    instrumenttype: str    # OPTIDX for index options
    exch_seg: str          # NFO for options
    option_type: Optional[OptionType]


def _parse_expiry(s: str) -> Optional[date]:
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d%b%Y").date()   # e.g. 30JAN2025
    except ValueError:
        return None


def parse_record(rec: dict) -> Optional[Instrument]:
    sym = (rec.get("symbol") or "").upper()
    opt = OptionType.CE if sym.endswith("CE") else OptionType.PE if sym.endswith("PE") else None
    try:
        strike = float(rec.get("strike", 0)) / 100.0
    except (TypeError, ValueError):
        strike = 0.0
    try:
        lot = int(float(rec.get("lotsize", 0)))
    except (TypeError, ValueError):
        lot = 0
    return Instrument(
        token=str(rec.get("token", "")),
        symbol=sym,
        name=(rec.get("name") or "").upper(),
        expiry=_parse_expiry(rec.get("expiry", "")),
        strike=strike,
        lotsize=lot,
        instrumenttype=rec.get("instrumenttype", ""),
        exch_seg=rec.get("exch_seg", ""),
        option_type=opt,
    )


class InstrumentMaster:
    def __init__(self, instruments: List[Instrument]) -> None:
        self.all = instruments
        # keep only index options for fast lookup
        self.options = [i for i in instruments
                        if i.instrumenttype == "OPTIDX" and i.option_type is not None]

    @classmethod
    def load_from_records(cls, records: List[dict]) -> "InstrumentMaster":
        parsed = [p for p in (parse_record(r) for r in records) if p is not None]
        return cls(parsed)

    @classmethod
    def load_from_url(cls, url: str = SCRIP_MASTER_URL) -> "InstrumentMaster":
        import httpx
        data = httpx.get(url, timeout=30).json()
        return cls.load_from_records(data)

    # --- ATM resolution --------------------------------------------------
    @staticmethod
    def atm_strike(spot: float, step: int = 50) -> float:
        return round(spot / step) * step

    def nearest_expiry(self, name: str = "NIFTY", on: Optional[date] = None) -> Optional[date]:
        on = on or date.today()
        future = sorted({i.expiry for i in self.options
                         if i.name == name and i.expiry and i.expiry >= on})
        return future[0] if future else None

    def find_atm_option(self, spot: float, option_type: OptionType, name: str = "NIFTY",
                        offset: int = 0, step: int = 50,
                        expiry: Optional[date] = None) -> Optional[Instrument]:
        atm = self.atm_strike(spot, step)
        # offset moves OTM: higher strikes for CE, lower for PE
        strike = atm + offset * step if option_type == OptionType.CE else atm - offset * step
        exp = expiry or self.nearest_expiry(name)
        for inst in self.options:
            if (inst.name == name and inst.option_type == option_type
                    and abs(inst.strike - strike) < 1e-6 and inst.expiry == exp):
                return inst
        return None