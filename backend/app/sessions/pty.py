"""PTY <-> child-process bridge (Linux/POSIX).

Spawns `claude` attached to a pseudo-terminal, registers the master fd with the
asyncio loop via add_reader (non-blocking reads), and feeds output into the
Session's ring buffer + connected clients. Resize uses TIOCSWINSZ.

POSIX-only by nature: os.openpty / fcntl / termios / killpg do not exist on
native Windows. The module still IMPORTS on Windows (so the app can be imported
for tests/linting on the dev host); spawn() raises a clear error there. Always
run the backend inside the Linux container.
"""

from __future__ import annotations

import asyncio
import os
import signal
import struct
from typing import TYPE_CHECKING

try:
    import fcntl
    import termios

    _POSIX = True
except ImportError:  # Windows dev host
    _POSIX = False

from app.core.telemetry import get_logger

if TYPE_CHECKING:
    from app.sessions.session import Session

log = get_logger("perseverance.pty")

_READ_SIZE = 65536


def set_winsize(fd: int, rows: int, cols: int) -> None:
    if not _POSIX:
        return
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


async def spawn(
    session: "Session",
    argv: list[str],
    env: dict[str, str],
    cwd: str,
    *,
    rows: int,
    cols: int,
) -> None:
    if not _POSIX:
        raise RuntimeError(
            "PTY streaming requires a POSIX/Linux host. Run the backend inside the "
            "container (docker compose), not via host Python on Windows."
        )
    master_fd, slave_fd = os.openpty()
    set_winsize(master_fd, rows, cols)
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        cwd=cwd,
        env=env,
        start_new_session=True,  # own session/pgid: clean signal + killpg semantics
        close_fds=True,
    )
    os.close(slave_fd)  # the child holds it now
    os.set_blocking(master_fd, False)
    session.proc = proc
    session.master_fd = master_fd

    loop = asyncio.get_running_loop()
    loop.add_reader(master_fd, _on_readable, session, loop, master_fd)
    log.info("spawned claude pty", extra={"sid": session.id, "pid": proc.pid})


def _on_readable(session: "Session", loop: asyncio.AbstractEventLoop, fd: int) -> None:
    try:
        data = os.read(fd, _READ_SIZE)
    except BlockingIOError:
        return
    except OSError:
        # EIO on Linux when the child closes the slave (process exit) — expected.
        _detach(loop, fd)
        return
    if not data:
        _detach(loop, fd)
        return
    session.feed(data)


def _detach(loop: asyncio.AbstractEventLoop, fd: int) -> None:
    try:
        loop.remove_reader(fd)
    except Exception:  # noqa: BLE001
        pass


def _drain(session: "Session", fd: int) -> None:
    """Non-blocking read of any remaining buffered output into the ring."""
    while True:
        try:
            data = os.read(fd, _READ_SIZE)
        except (BlockingIOError, OSError):
            return
        if not data:
            return
        session.feed(data)


async def terminate(session: "Session", *, grace: float = 5.0) -> None:
    proc = session.proc
    loop = asyncio.get_running_loop()

    if proc is not None and proc.returncode is None:
        pgid = None
        try:
            pgid = os.getpgid(proc.pid)
        except (ProcessLookupError, PermissionError, OSError):
            pgid = None
        try:
            if pgid is not None:
                os.killpg(pgid, signal.SIGTERM)
            else:
                proc.terminate()
        except (ProcessLookupError, OSError):
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=grace)
        except asyncio.TimeoutError:
            try:
                if pgid is not None:
                    os.killpg(pgid, signal.SIGKILL)
                else:
                    proc.kill()
            except (ProcessLookupError, OSError):
                pass
            try:
                await proc.wait()
            except Exception:  # noqa: BLE001
                pass

    # Detach the live reader, capture any trailing output, then close the fd
    # (so the final bytes the child flushed before exiting are not lost).
    if session.master_fd is not None:
        fd = session.master_fd
        _detach(loop, fd)
        _drain(session, fd)
        try:
            os.close(fd)
        except OSError:
            pass
        session.master_fd = None
