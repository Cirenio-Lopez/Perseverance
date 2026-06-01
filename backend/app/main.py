"""FastAPI application factory + lifespan wiring."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import bitbucket, health, jira, sessions, ws
from app.core.config import get_settings
from app.core.store import InMemorySessionStore
from app.core.telemetry import configure_logging, get_logger
from app.mcp.pool import McpPool
from app.sessions.manager import SessionManager
from app.sessions.reaper import Reaper

log = get_logger("perseverance.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)

    store = InMemorySessionStore()
    pool = McpPool(settings)
    manager = SessionManager(settings=settings, store=store, pool=pool)
    reaper = Reaper(manager)

    app.state.settings = settings
    app.state.store = store
    app.state.pool = pool
    app.state.manager = manager
    app.state.reaper = reaper

    await reaper.start()
    log.info("perseverance backend started", extra={"max_sessions": settings.max_sessions})
    try:
        yield
    finally:
        log.info("shutting down: terminating all sessions")
        await reaper.stop()
        await manager.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Perseverance", version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(jira.router, prefix="/api/jira", tags=["jira"])
    app.include_router(bitbucket.router, prefix="/api/bitbucket", tags=["bitbucket"])
    app.include_router(sessions.router, prefix="/api/sessions", tags=["sessions"])
    app.include_router(ws.router, prefix="/api/sessions", tags=["ws"])

    # Serve the built frontend (prod single-container). In dev the Vite server
    # runs separately and proxies /api to this backend.
    static_dir = settings.perseverance_static_dir or os.environ.get("PERSEVERANCE_STATIC_DIR")
    if static_dir and os.path.isdir(static_dir):
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

    return app


app = create_app()
