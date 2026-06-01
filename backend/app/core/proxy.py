"""LiteLLM proxy reachability check.

Claude Code reaches the model by POSTing the Anthropic Messages API to the
proxy root + /v1/messages. We replicate a tiny request here to (a) gate /readyz
and (b) fail a session fast (before spawning a PTY) if the proxy or a model tier
is misconfigured. Both `claude-main` and `claude-haiku` must answer, or Claude
Code's background tier will 404 at runtime.
"""

from __future__ import annotations

import httpx

from app.core.config import Settings
from app.core.telemetry import get_logger

log = get_logger("perseverance.proxy")


async def check_model(settings: Settings, model: str, *, timeout: float = 15.0) -> tuple[bool, str]:
    """POST a 1-token ping for `model`. Returns (ok, detail)."""
    if not settings.auth_token:
        return False, "no proxy auth token configured (set ANTHROPIC_AUTH_TOKEN or LITELLM_MASTER_KEY)"
    url = settings.anthropic_base_url.rstrip("/") + "/v1/messages"
    headers = {
        "Authorization": f"Bearer {settings.auth_token}",
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body = {
        "model": model,
        "max_tokens": 16,
        "messages": [{"role": "user", "content": "ping"}],
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=body)
    except Exception as exc:  # noqa: BLE001 - report any connectivity failure
        log.warning("proxy ping failed", extra={"model": model, "error": str(exc)})
        return False, f"{type(exc).__name__}: {exc}"
    if resp.status_code == 200:
        return True, "ok"
    detail = f"HTTP {resp.status_code}: {resp.text[:300]}"
    log.warning("proxy ping non-200", extra={"model": model, "detail": detail})
    return False, detail


async def smoke_test(settings: Settings) -> dict[str, dict[str, object]]:
    """Check both model tiers. Returns {model: {ok, detail}}."""
    result: dict[str, dict[str, object]] = {}
    for model in (settings.anthropic_model, settings.anthropic_default_haiku_model):
        ok, detail = await check_model(settings, model)
        result[model] = {"ok": ok, "detail": detail}
    return result
