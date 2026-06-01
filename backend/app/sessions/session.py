"""Live per-session state: the PTY process, scrollback ring buffer, and clients."""

from __future__ import annotations

import asyncio
import os
import time

from app.core.models import RepoState, SessionInfo, SessionStatus
from app.sessions import pty
from app.sessions.backpressure import TerminalClient


class Session:
    def __init__(
        self,
        *,
        session_id: str,
        issue_key: str,
        workspace_dir: str,
        home_dir: str,
        sentinel_path: str,
        manifest_path: str,
        ring_cap: int,
    ) -> None:
        self.id = session_id
        self.issue_key = issue_key
        self.workspace_dir = workspace_dir
        self.home_dir = home_dir
        self.sentinel_path = sentinel_path
        self.manifest_path = manifest_path
        self.ring_cap = ring_cap

        self.ring = bytearray()
        self.clients: set[TerminalClient] = set()

        self.proc: asyncio.subprocess.Process | None = None
        self.master_fd: int | None = None
        self.monitor_task: asyncio.Task | None = None

        self.status: SessionStatus = SessionStatus.CREATING
        self.repos: list[RepoState] = []
        self.created_at = time.time()
        self.last_active = self.created_at
        self.pr_url: str | None = None
        self.cost_usd: float | None = None
        self.exit_code: int | None = None
        self.error: str | None = None
        self.delivery_done = False
        self.stopping = False  # set when an operator/reaper is tearing the session down

        self.cols = 120
        self.rows = 30

    # ---- output fan-out ----
    def feed(self, data: bytes) -> None:
        self.ring.extend(data)
        excess = len(self.ring) - self.ring_cap
        if excess > 0:
            del self.ring[:excess]
        self.last_active = time.time()
        for client in list(self.clients):
            client.offer(data)

    def feed_text(self, text: str) -> None:
        self.feed(text.encode("utf-8", errors="replace"))

    def snapshot(self) -> bytes:
        return bytes(self.ring)

    def add_client(self, client: TerminalClient) -> None:
        self.clients.add(client)

    def remove_client(self, client: TerminalClient) -> None:
        self.clients.discard(client)

    # ---- input ----
    def write_stdin(self, data: bytes) -> None:
        if self.master_fd is not None:
            try:
                os.write(self.master_fd, data)
            except OSError:
                pass
            self.last_active = time.time()

    def resize(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        if self.master_fd is not None:
            try:
                pty.set_winsize(self.master_fd, rows, cols)
            except OSError:
                pass

    def to_info(self) -> SessionInfo:
        return SessionInfo(
            session_id=self.id,
            status=self.status,
            issue_key=self.issue_key,
            repos=self.repos,
            ws_url=f"/api/sessions/{self.id}/terminal",
            pr_url=self.pr_url,
            cost_usd=self.cost_usd,
            created_at=self.created_at,
            last_active=self.last_active,
            exit_code=self.exit_code,
            error=self.error,
        )
