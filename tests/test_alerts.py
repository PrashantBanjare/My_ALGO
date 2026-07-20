"""Tests for alert sinks and the engine -> alerts integration."""
import asyncio
from datetime import datetime, timezone

from app.alerts.base import ConsoleAlerts, NoOpAlerts, format_entry, format_exit
from app.alerts.telegram import TelegramAlerts
from app.core.enums import ExitReason, OptionType, Side
from app.core.models import Position

T0 = datetime(2026, 6, 27, 10, 0, tzinfo=timezone.utc)


def a_position(exit_price=None, realized=None):
    p = Position(symbol="NIFTY_ATM_CE", option_type=OptionType.CE, side=Side.BUY,
                 qty=300, entry_price=100, entry_time=T0, ltp=exit_price or 104,
                 stop_loss=104.5, highest_price=105)
    if exit_price is not None:
        p.exit_price = exit_price
        p.exit_time = T0
    return p


def test_format_entry_and_exit():
    p = a_position(exit_price=104)
    e = format_entry(p)
    assert "ENTRY" in e and "NIFTY_ATM_CE" in e and "300" in e and "97" not in e
    x = format_exit(p, ExitReason.SL_HIT)
    assert "STOP-LOSS HIT" in x
    assert "+1200" in x or "1200" in x      # (104-100)*300


def test_console_alerts_capture():
    c = ConsoleAlerts()

    async def go():
        await c.entry(a_position())
        await c.exit(a_position(exit_price=104), ExitReason.SQUARE_OFF)
        await c.system("daily loss limit reached")

    asyncio.run(go())
    assert len(c.messages) == 3
    assert c.messages[0].startswith("ENTRY")
    assert "SQUARE-OFF" in c.messages[1]
    assert c.messages[2].startswith("SYSTEM")


def test_telegram_noop_when_unconfigured():
    t = TelegramAlerts(token="", chat_id="")
    assert t.enabled is False
    # must not raise even though nothing is configured
    asyncio.run(t.entry(a_position()))


def test_telegram_builds_payload_with_fake_client():
    sent = {}

    class FakeClient:
        async def post(self, url, json):
            sent["url"] = url
            sent["json"] = json

    t = TelegramAlerts(token="TOKEN", chat_id="CHAT", client=FakeClient())
    asyncio.run(t.entry(a_position()))

    assert sent["url"].endswith("/botTOKEN/sendMessage")
    assert sent["json"]["chat_id"] == "CHAT"
    assert "ENTRY" in sent["json"]["text"]


def test_telegram_failure_does_not_raise():
    class BoomClient:
        async def post(self, url, json):
            raise ConnectionError("telegram down")

    t = TelegramAlerts(token="TOKEN", chat_id="CHAT", client=BoomClient())
    # should swallow the error -- trading must never break because of an alert
    asyncio.run(t.system("test"))


def test_engine_fires_entry_and_exit_alerts():
    # reuse the engine integration harness
    from tests.test_engine_loop import build, nifty, option

    engine, risk, tm, store = build()
    alerts = ConsoleAlerts()
    engine.alerts = alerts

    async def go():
        await engine.start()
        await engine.process_tick(nifty(100, 0, 0))
        await engine.process_tick(nifty(101, 0, 30))
        await engine.process_tick(nifty(102, 1, 5))      # entry
        await engine.process_tick(option(103, 2))
        await engine.process_tick(option(105, 3))
        await engine.process_tick(option(104, 4))        # SL hit -> exit

    asyncio.run(go())
    joined = " ".join(alerts.messages)
    assert "ENTRY" in joined
    assert "STOP-LOSS HIT" in joined