"""FastAPI dependency accessors for shared app state."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request

from app.core.config import Settings
from app.core.config import get_settings as _get_settings

if TYPE_CHECKING:
    from app.mcp.pool import McpPool
    from app.sessions.manager import SessionManager


def get_settings() -> Settings:
    return _get_settings()


def get_pool(request: Request) -> "McpPool":
    return request.app.state.pool


def get_manager(request: Request) -> "SessionManager":
    return request.app.state.manager
