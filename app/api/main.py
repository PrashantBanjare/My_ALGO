"""FastAPI app entrypoint.

Run with:  uvicorn app.api.main:app --host 0.0.0.0 --port 8000

The lifespan assembles the runtime: it connects Redis (hot state) and Postgres
(trade/signal history) if they are configured AND reachable, and otherwise falls
back cleanly to in-memory state with history disabled -- so the app always boots,
whether you're running a quick local paper session or the full Docker stack.

If a live market feed is injected the engine loop runs as a background task.
CORS is open for local dashboard development; tighten it for any real deployment.
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

from app.api.routes import router
from app.api.service import build_services
from app.api.ws import ws_router
from app.core.config import settings

logger = logging.getLogger("api")


async def _build_io():
    """Return (state_store, trade_repo, signal_repo), degrading gracefully."""
    state_store = trade_repo = signal_repo = None
    redis_client = db_engine = None

    # Redis -- hot state for restart recovery
    try:
        if settings.redis_url:
            import redis.asyncio as aioredis
            redis_client = aioredis.from_url(settings.redis_url)
            await redis_client.ping()
            from app.state.state_store import RedisStateStore
            state_store = RedisStateStore(redis_client)
    except Exception as e:
        logger.warning("Redis unavailable (%s) -- using in-memory state.", e)
        redis_client = None

    # Postgres -- durable trade/signal history
    try:
        if settings.database_url and "sqlite" not in settings.database_url:
            from app.state.db import make_engine, make_session_factory, init_db
            db_engine = make_engine(settings.database_url)
            await init_db(db_engine)              # idempotent create_all; Alembic for real migrations
            sf = make_session_factory(db_engine)
            from app.state.repositories import SignalRepository, TradeRepository
            trade_repo, signal_repo = TradeRepository(sf), SignalRepository(sf)
    except Exception as e:
        logger.warning("Postgres unavailable (%s) -- trade history disabled.", e)
        db_engine = None

    return state_store, trade_repo, signal_repo, redis_client, db_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    state_store, trade_repo, signal_repo, redis_client, db_engine = await _build_io()

    services = build_services(state_store=state_store, trade_repo=trade_repo,
                              signal_repo=signal_repo)
    app.state.services = services

    task = None
    if services.feed is not None:                 # inject a live feed to actually trade
        task = asyncio.create_task(services.engine.run())
        services.runner_task = task

    yield

    if task is not None:
        task.cancel()
    if redis_client is not None:
        await redis_client.aclose()
    if db_engine is not None:
        await db_engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="Nifty50 Options Algo", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(ws_router)

    @app.get("/", response_class=HTMLResponse)
    async def dashboard():
        path = "dashboard/index.html"
        if os.path.exists(path):
            return FileResponse(path)
        return HTMLResponse(
            "<h2>Dashboard not found</h2><p>Run from the project root, or open "
            "dashboard/index.html directly.</p>", status_code=200)

    return app


app = create_app()