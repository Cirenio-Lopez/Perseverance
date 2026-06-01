"""Per-client outbound buffering with overflow -> resync.

Each connected WebSocket gets a TerminalClient with a bounded queue. If a client
falls behind and the queue fills, we drop its backlog and flag `need_resync`; the
sender (in api/ws.py) then sends a fresh full ring-buffer snapshot so the
terminal re-renders consistently instead of showing corrupted/partial output.
"""

from __future__ import annotations

import asyncio


class TerminalClient:
    def __init__(self, maxsize: int = 1024) -> None:
        self.queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=maxsize)
        self.need_resync: bool = False

    def offer(self, data: bytes) -> None:
        if self.need_resync:
            return  # backlog already dropped; sender will resync from the ring
        try:
            self.queue.put_nowait(data)
        except asyncio.QueueFull:
            self.need_resync = True
            self._drain()

    def _drain(self) -> None:
        try:
            while True:
                self.queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
