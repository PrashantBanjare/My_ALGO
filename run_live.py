"""Live (or live-data paper) entrypoint for Angel One.

This wires the real Angel feed + ATM selector into the same engine you tested,
then runs it. With MODE=paper (default) it trades on LIVE ticks but with the
PaperBroker -- exactly what you want before risking money. Switching to real
orders is the separate, deliberate edit in app/broker/live.py.

Run:
    pip install smartapi-python pyotp
    # fill ANGEL_* and BROKER_API_KEY in .env
    python run_live.py
"""
import asyncio
import logging

from app.api.service import build_services
from app.core.config import settings
from app.data.angel_feed import AngelOneFeed
from app.data.angel_selector import AngelOneOptionSelector
from app.data.instruments import InstrumentMaster

logging.basicConfig(level=logging.INFO)


async def main(strike_offset: int = 0, step: int = 50) -> None:
    instruments = InstrumentMaster.load_from_url()       # downloads the scrip master

    feed = AngelOneFeed(
        api_key=settings.broker_api_key,
        client_code=settings.angel_client_code,
        pin=settings.angel_pin,
        totp_secret=settings.angel_totp_secret,
        signal_symbol="NIFTY",
        index_token=settings.angel_index_token,
    )
    selector = AngelOneOptionSelector(instruments, feed, step=step, offset=strike_offset)

    services = build_services(feed=feed)
    services.engine.decision_engine.selector = selector  # use the real ATM selector
    services.engine.ml = services.engine.ml              # (keeps any loaded ML model)

    await services.engine.start()
    print(f"Live data engine running in {settings.mode.value} mode. Ctrl-C to stop.")
    await services.engine.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("stopped.")