"""Tolerant helpers for normalizing varied MCP tool output into our DTOs.

The proprietary Jira/Bitbucket MCP servers may return slightly different shapes
(nested Jira `fields`, Bitbucket Cloud vs Server, wrapped lists, etc.). These
helpers cope with the common variants; if your servers differ, this module and
the two routers are the only places to adjust.
"""

from __future__ import annotations

from typing import Any


def as_list(raw: Any, keys: tuple[str, ...] = ("issues", "values", "results", "items", "data")) -> list[Any]:
    """Best-effort extraction of a list from a tool result."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in keys:
            value = raw.get(key)
            if isinstance(value, list):
                return value
        # A single object — treat as a one-element list.
        return [raw]
    return []


def first(d: Any, *names: str, default: Any = None) -> Any:
    """Return the first present, non-None value among `names` in dict `d`."""
    if not isinstance(d, dict):
        return default
    for name in names:
        if name in d and d[name] is not None:
            return d[name]
    return default


def adf_to_text(value: Any) -> str:
    """Flatten Atlassian Document Format (or plain strings) to text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if value.get("type") == "text" and "text" in value:
            return str(value["text"])
        parts = [adf_to_text(c) for c in value.get("content", [])]
        return "".join(parts)
    if isinstance(value, list):
        return "".join(adf_to_text(v) for v in value)
    return str(value)


def name_of(value: Any) -> str | None:
    """Pull a human name from either a string or an object like {name|displayName|key}."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return first(value, "displayName", "name", "key", "emailAddress")
    return str(value)
