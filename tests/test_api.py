"""API tests using FastAPI's TestClient."""
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.enums import OptionType


def client():
    app = create_app()
    return TestClient(app)


def test_status_starts_stopped():
    with client() as c:
        r = c.get("/api/status")
        assert r.status_code == 200
        assert r.json()["bot_state"] == "stopped"
        assert r.json()["has_position"] is False


def test_start_stop_controls():
    with client() as c:
        assert c.post("/api/control/start").json()["bot_state"] == "running"
        assert c.get("/api/status").json()["bot_state"] == "running"
        assert c.post("/api/control/stop").json()["bot_state"] == "stopped"


def test_emergency_exit_returns_ok():
    with client() as c:
        c.post("/api/control/start")
        r = c.post("/api/control/emergency-exit")
        assert r.status_code == 200 and r.json()["ok"] is True
        assert r.json()["bot_state"] == "stopped"


def test_strategy_toggle():
    with client() as c:
        status = c.get("/api/strategies").json()
        name = next(iter(status))
        c.post(f"/api/strategies/{name}/disable")
        assert c.get("/api/strategies").json()[name] is False
        c.post(f"/api/strategies/{name}/enable")
        assert c.get("/api/strategies").json()[name] is True


def test_unknown_strategy_404():
    with client() as c:
        assert c.post("/api/strategies/nope/enable").status_code == 404


def test_position_and_pnl_reflect_open_trade():
    app = create_app()
    with TestClient(app) as c:
        # open a position directly on the live trade manager, then read it via the API
        tm = app.state.services.trade_manager
        tm.open("NIFTY_ATM_CE", OptionType.CE, entry_price=100, qty=300,
                entry_time=datetime(2026, 6, 27, 10, 0, tzinfo=timezone.utc))
        tm.on_tick(106)                        # move price up -> unrealized profit

        pos = c.get("/api/position").json()
        assert pos["position"]["symbol"] == "NIFTY_ATM_CE"
        assert pos["unrealized_pnl"] == (106 - 100) * 300

        pnl = c.get("/api/pnl").json()
        assert pnl["unrealized"] == (106 - 100) * 300


def test_trades_endpoint_empty_without_db():
    with client() as c:
        body = c.get("/api/trades").json()
        assert body["trades"] == []
        assert body["stats"]["count"] == 0


def test_websocket_pushes_snapshot():
    with client() as c:
        with c.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
            assert "bot_state" in msg
            assert "total_pnl_today" in msg
            assert "strategies" in msg