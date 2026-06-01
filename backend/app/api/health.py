"""Liveness + readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.core import proxy
from app.core.config import Settings
from app.deps import get_settings

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Verify the proxy + both MCP servers are reachable before accepting sessions."""
    pool = request.app.state.pool
    manager = request.app.state.manager

    proxy_results = await proxy.smoke_test(settings)
    litellm_ok = all(bool(v["ok"]) for v in proxy_results.values())

    jira_ok, jira_detail = await pool.ping_jira()
    bitbucket_ok, bitbucket_detail = await pool.ping_bitbucket()

    ready = litellm_ok and jira_ok and bitbucket_ok
    return {
        "status": "ok" if ready else "degraded",
        "litellm_reachable": litellm_ok,
        "litellm_models": proxy_results,
        "mcp_jira_ok": jira_ok,
        "mcp_jira_detail": jira_detail,
        "mcp_bitbucket_ok": bitbucket_ok,
        "mcp_bitbucket_detail": bitbucket_detail,
        "active_sessions": manager.active_count,
        "max_sessions": settings.max_sessions,
    }
