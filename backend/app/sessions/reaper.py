"""Background task that times out idle / over-budget sessions and sweeps disk."""

from __future__ import annotations

import asyncio

from app.core.telemetry import get_logger

log = get_logger("perseverance.reaper")


class Reaper:
    def __init__(self, manager, interval_s: float = 30.0) -> None:
        self.manager = manager
        self.interval_s = interval_s
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(self.interval_s)
                await self.manager.reap_idle()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("reaper iteration failed")
