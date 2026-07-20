"""Live dashboard websocket.

On connect it pushes a snapshot immediately, then a fresh one every interval, so
the dashboard always shows current P&L, the open position and its trailing SL,
and the bot state without polling. (Polling-push is plenty for a personal
dashboard; this can later be upgraded to event-driven push from the engine.)
"""
import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.service import snapshot

ws_router = APIRouter()


@ws_router.websocket("/ws")
async def dashboard_ws(websocket: WebSocket):
    await websocket.accept()
    services = websocket.app.state.services
    try:
        while True:
            await websocket.send_json(snapshot(services))
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        return