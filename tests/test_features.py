"""Tests for the new dashboard features: lots, live/paper switch, feed connect, backtest."""
import io

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import settings


def client():
    return TestClient(create_app())


def test_set_lots_manual_and_auto():
    with client() as c:
        r = c.post("/api/config/lots", json={"lots": 3})
        assert r.json()["fixed_lots"] == 3
        assert "manual" in r.json()["mode"]
        # snapshot reflects it
        assert c.get("/api/status").json()["fixed_lots"] == 3
        # back to auto
        r = c.post("/api/config/lots", json={"lots": 0})
        assert r.json()["fixed_lots"] == 0
        assert "auto" in r.json()["mode"]


def test_go_live_requires_password():
    original = settings.live_mode_password
    settings.live_mode_password = "secret123"
    try:
        with client() as c:
            # wrong password -> 403
            assert c.post("/api/control/go-live", json={"password": "nope"}).status_code == 403
            assert c.get("/api/status").json()["broker_mode"] == "paper"
            # correct password -> armed live
            r = c.post("/api/control/go-live", json={"password": "secret123"})
            assert r.status_code == 200 and r.json()["broker_mode"] == "live"
            assert c.get("/api/status").json()["broker_mode"] == "live"
            # back to paper
            r = c.post("/api/control/go-paper")
            assert r.json()["broker_mode"] == "paper"
    finally:
        settings.live_mode_password = original


def test_go_live_blocked_without_password_set():
    original = settings.live_mode_password
    settings.live_mode_password = ""
    try:
        with client() as c:
            assert c.post("/api/control/go-live", json={"password": "anything"}).status_code == 403
    finally:
        settings.live_mode_password = original


def test_connect_feed_fails_gracefully_without_creds():
    with client() as c:
        r = c.post("/api/control/connect-feed")
        assert r.status_code == 400          # SDK not installed / creds missing -> clean error
        assert "message" in r.json()["detail"] or isinstance(r.json()["detail"], str)


def test_backtest_button_with_uploaded_csv():
    # build a small rising-then-falling CSV in memory
    lines = ["timestamp,open,high,low,close,volume"]
    base = "2026-06-27T10:%02d:00+00:00"
    price = 100.0
    for i in range(20):
        price += 1
        lines.append(f"{base % i},{price},{price+0.6},{price-0.6},{price},1000")
    for i in range(20, 26):
        price -= 2
        lines.append(f"{base % i},{price},{price+0.6},{price-0.6},{price},1000")
    csv_bytes = "\n".join(lines).encode()

    with client() as c:
        r = c.post("/api/backtest",
                   files={"file": ("data.csv", io.BytesIO(csv_bytes), "text/csv")})
        assert r.status_code == 200
        m = r.json()
        assert "candles" in m and m["candles"] == 26
        # a backtest ran and produced metric keys (may be 0 trades depending on signals)
        assert "trades" in m