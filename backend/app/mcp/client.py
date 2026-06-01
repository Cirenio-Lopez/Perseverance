"""Thin async stdio MCP client used by the REST control plane.

Spawn-per-call: each call starts the MCP server, initializes, runs one tool (or
lists tools), and tears the server down. This is simple and robust for the
infrequent UI list/get calls; a persistent connection pool is a later
optimization (and a prod seam). The per-session `claude` processes get their own
copies of these servers via `--mcp-config` — this client is a separate tree.

IMPORTANT (verified): the MCP Python SDK does NOT inherit the parent process
environment into the spawned server. `StdioServerParameters(env=...)` is used
AS-IS (it replaces the environment), so callers must include PATH + interpreter
vars (use `default_environment()`) alongside the credential vars.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

try:  # SDK exposes the minimal safe inherited-env allowlist; fall back if renamed.
    from mcp.client.stdio import get_default_environment as _sdk_default_env
except Exception:  # noqa: BLE001
    _sdk_default_env = None

from app.core.telemetry import get_logger

log = get_logger("perseverance.mcp")

_FALLBACK_ENV_KEYS = (
    "PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE",
    "TERM", "TMPDIR", "PYTHONPATH", "VIRTUAL_ENV",
    "SystemRoot", "PATHEXT", "APPDATA", "USERPROFILE",  # Windows dev
)


def default_environment() -> dict[str, str]:
    if _sdk_default_env is not None:
        return dict(_sdk_default_env())
    return {k: v for k, v in os.environ.items() if k in _FALLBACK_ENV_KEYS}


def _parse_result(result: Any) -> Any:
    """Coerce a CallToolResult into a Python object (dict/list/str).

    Prefers structured content; otherwise concatenates text blocks and attempts
    JSON, falling back to raw text.
    """
    structured = getattr(result, "structuredContent", None) or getattr(
        result, "structured_content", None
    )
    if structured:
        # Some servers wrap the payload as {"result": ...}.
        if isinstance(structured, dict) and set(structured.keys()) == {"result"}:
            return structured["result"]
        return structured

    texts: list[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            texts.append(text)
    joined = "\n".join(texts).strip()
    if not joined:
        return None
    try:
        return json.loads(joined)
    except (json.JSONDecodeError, ValueError):
        return joined


class McpClient:
    async def call_tool(
        self,
        argv: list[str],
        env: dict[str, str],
        tool: str,
        arguments: dict[str, Any] | None = None,
        *,
        startup_timeout: float,
        tool_timeout: float,
    ) -> Any:
        params = StdioServerParameters(command=argv[0], args=argv[1:], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), timeout=startup_timeout)
                result = await asyncio.wait_for(
                    session.call_tool(tool, arguments or {}), timeout=tool_timeout
                )
        if getattr(result, "isError", False):
            raise RuntimeError(f"MCP tool '{tool}' returned an error: {_parse_result(result)}")
        return _parse_result(result)

    async def list_tools(
        self, argv: list[str], env: dict[str, str], *, startup_timeout: float
    ) -> list[str]:
        params = StdioServerParameters(command=argv[0], args=argv[1:], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), timeout=startup_timeout)
                listing = await asyncio.wait_for(session.list_tools(), timeout=startup_timeout)
        return [t.name for t in listing.tools]
