"""HTTP API: manual controls + dashboard data.

Control:
  POST /api/control/start            -- begin opening new positions
  POST /api/control/stop             -- stop opening new positions
  POST /api/control/emergency-exit   -- flatten everything now, stop the bot
  POST /api/strategies/{name}/enable | /disable
Data:
  GET  /api/status                   -- full snapshot (bot state, pnl, position, ...)
  GET  /api/position                 -- current open position + unrealized pnl
  GET  /api/pnl                      -- realized/unrealized/total + limits
  GET  /api/strategies               -- which strategies are on/off
  GET  /api/trades                   -- recent trades + win-rate stats
"""
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from app.api.service import (
    AppServices, snapshot, set_lots, go_live, go_paper, connect_angel_feed,
)

router = APIRouter(prefix="/api")


def get_services(request: Request) -> AppServices:
    return request.app.state.services


@router.get("/status")
async def get_status(s: AppServices = Depends(get_services)):
    return snapshot(s)


@router.post("/control/start")
async def control_start(s: AppServices = Depends(get_services)):
    await s.engine.start()
    return {"ok": True, "bot_state": s.engine.bot_state.value}


@router.post("/control/stop")
async def control_stop(s: AppServices = Depends(get_services)):
    await s.engine.stop()
    return {"ok": True, "bot_state": s.engine.bot_state.value}


@router.post("/control/emergency-exit")
async def control_emergency(s: AppServices = Depends(get_services)):
    await s.engine.emergency_exit_all()
    return {"ok": True, "bot_state": s.engine.bot_state.value}


@router.get("/position")
async def get_position(s: AppServices = Depends(get_services)):
    tm = s.trade_manager
    if not tm.has_open_position:
        return {"position": None}
    return {"position": tm.position.model_dump(mode="json"),
            "unrealized_pnl": round(tm.position.unrealized_pnl, 2)}


@router.get("/pnl")
async def get_pnl(s: AppServices = Depends(get_services)):
    tm = s.trade_manager
    unreal = tm.position.unrealized_pnl if tm.has_open_position else 0.0
    return {
        "realized_today": round(s.risk.realized_pnl_today, 2),
        "unrealized": round(unreal, 2),
        "total": round(s.risk.realized_pnl_today + unreal, 2),
        "max_daily_loss": s.risk.cfg.max_daily_loss,
        "daily_profit_target": s.risk.cfg.daily_profit_target,
    }


@router.get("/strategies")
async def get_strategies(s: AppServices = Depends(get_services)):
    return s.registry.status()


@router.post("/strategies/{name}/enable")
async def enable_strategy(name: str, s: AppServices = Depends(get_services)):
    if name not in s.registry.status():
        raise HTTPException(404, f"unknown strategy: {name}")
    s.registry.enable(name)
    return s.registry.status()


@router.post("/strategies/{name}/disable")
async def disable_strategy(name: str, s: AppServices = Depends(get_services)):
    if name not in s.registry.status():
        raise HTTPException(404, f"unknown strategy: {name}")
    s.registry.disable(name)
    return s.registry.status()


@router.get("/trades")
async def get_trades(s: AppServices = Depends(get_services)):
    if not s.trade_repo:
        return {"trades": [], "stats": {"count": 0, "wins": 0, "win_rate": 0.0, "total_pnl": 0.0}}
    rows = await s.trade_repo.list_trades()
    wins = sum(1 for r in rows if r.realized_pnl > 0)
    total = len(rows)
    trades = [{
        "symbol": r.symbol, "option_type": r.option_type, "qty": r.qty,
        "entry_price": r.entry_price, "exit_price": r.exit_price,
        "realized_pnl": r.realized_pnl, "exit_reason": r.exit_reason,
        "entry_time": r.entry_time.isoformat() if r.entry_time else None,
        "exit_time": r.exit_time.isoformat() if r.exit_time else None,
    } for r in rows]
    return {
        "trades": trades,
        "stats": {
            "count": total, "wins": wins,
            "win_rate": round(wins / total, 4) if total else 0.0,
            "total_pnl": round(sum(r.realized_pnl for r in rows), 2),
        },
    }


# --- lots (manual position size) ----------------------------------------

@router.post("/config/lots")
async def config_lots(payload: dict, s: AppServices = Depends(get_services)):
    lots = set_lots(s, int(payload.get("lots", 0)))
    return {"ok": True, "fixed_lots": lots, "mode": "manual" if lots > 0 else "auto (risk %)"}


# --- live / paper money switch (password protected) ---------------------

@router.post("/control/go-live")
async def control_go_live(payload: dict, s: AppServices = Depends(get_services)):
    ok, msg = go_live(s, str(payload.get("password", "")))
    if not ok:
        raise HTTPException(403, msg)
    return {"ok": True, "broker_mode": s.broker_mode, "message": msg}


@router.post("/control/go-paper")
async def control_go_paper(s: AppServices = Depends(get_services)):
    ok, msg = go_paper(s)
    return {"ok": ok, "broker_mode": s.broker_mode, "message": msg}


# --- connect the live Angel feed ----------------------------------------

@router.post("/control/connect-feed")
async def control_connect_feed(s: AppServices = Depends(get_services)):
    ok, msg = await connect_angel_feed(s)
    if not ok:
        raise HTTPException(400, msg)
    return {"ok": True, "message": msg}


# --- backtest by button (upload a CSV of candles) -----------------------

@router.post("/backtest")
async def run_backtest(file: UploadFile = File(...)):
    """Upload a CSV (timestamp,open,high,low,close,volume) and get metrics back."""
    import csv
    import io
    from app.core.config import settings
    from app.data.historical import load_candles_from_records
    from app.engine.signal_engine import SignalEngine
    from app.strategies.registry import build_default_registry, load_enabled_map
    from app.backtest.engine import BacktestEngine
    from app.backtest.metrics import compute_metrics

    raw = (await file.read()).decode("utf-8", errors="ignore")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if not rows:
        raise HTTPException(400, "CSV is empty or unreadable. Need columns: timestamp,open,high,low,close,volume")
    try:
        candles = load_candles_from_records(rows)
    except Exception as e:
        raise HTTPException(400, f"Could not parse candles: {e}")

    try:
        enabled_map = load_enabled_map("config/strategies.yaml")
    except Exception:
        enabled_map = {}
    registry = build_default_registry(enabled_map)
    engine = BacktestEngine(registry, SignalEngine(min_votes=2, min_confidence=0.6),
                            trailing=settings.trailing, risk=settings.risk)
    result = engine.run(candles)
    metrics = compute_metrics(result.trades, capital=settings.risk.capital)
    metrics["candles"] = len(candles)
    return metrics