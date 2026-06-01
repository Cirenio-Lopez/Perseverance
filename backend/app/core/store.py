"""Session metadata persistence.

The live PTY/process state lives in the SessionManager; this store holds
serializable `SessionInfo` *snapshots* so GET endpoints keep working even after
a session's live object has been reaped. In-memory for the MVP, but kept behind
a small interface so it can move to DynamoDB (prod seam #4) without touching
callers.
"""

from __future__ import annotations

from typing import Protocol

from app.core.models import SessionInfo


class SessionStore(Protocol):
    def put(self, info: SessionInfo) -> None: ...
    def get(self, session_id: str) -> SessionInfo | None: ...
    def list(self) -> list[SessionInfo]: ...
    def delete(self, session_id: str) -> None: ...


class InMemorySessionStore:
    def __init__(self) -> None:
        self._items: dict[str, SessionInfo] = {}

    def put(self, info: SessionInfo) -> None:
        self._items[info.session_id] = info

    def get(self, session_id: str) -> SessionInfo | None:
        return self._items.get(session_id)

    def list(self) -> list[SessionInfo]:
        return sorted(self._items.values(), key=lambda i: i.created_at, reverse=True)

    def delete(self, session_id: str) -> None:
        self._items.pop(session_id, None)
