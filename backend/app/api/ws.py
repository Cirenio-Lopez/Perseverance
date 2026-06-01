"""WebSocket terminal channel.

Bidirectional bridge between the browser xterm.js and the session PTY:

  CONNECT  -> server replays the ring-buffer scrollback (so a refresh re-renders
              any pending approval prompt), then attaches to live output.
  client -> server : TEXT JSON  {type:'stdin',data} | {type:'resize',cols,rows}
  server -> client : BINARY     raw PTY bytes (xterm decodes UTF-8/ANSI)
                     TEXT JSON   control events {type:'status'|'error', ...}

Disconnect detaches the client but does NOT kill claude — the autonomous run
keeps buffering into the ring. (Tagged protocol, NOT xterm AttachAddon, which
cannot carry resize.)
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, WebSocket

from app.core.models import TERMINAL_STATUSES
from app.core.telemetry import get_logger
from app.sessions.backpressure import TerminalClient

router = APIRouter()
log = get_logger("perseverance.ws")

_COALESCE_S = 0.015
_MAX_FRAME = 256 * 1024


@router.websocket("/{sid}/terminal")
async def terminal(websocket: WebSocket, sid: str) -> None:
    await websocket.accept()
    manager = websocket.app.state.manager
    session = manager.get(sid)
    if session is None:
        await websocket.send_text(json.dumps({"type": "error", "message": "session not found"}))
        await websocket.close()
        return

    client = TerminalClient()
    session.add_client(client)
    try:
        # Replay scrollback, then announce current status. (Inside the try so a
        # disconnect during the handshake still hits the finally that detaches.)
        snapshot = session.snapshot()
        if snapshot:
            await websocket.send_bytes(snapshot)
        await websocket.send_text(json.dumps({"type": "status", "status": session.status.value}))

        recv_task = asyncio.create_task(_recv_loop(websocket, session))
        send_task = asyncio.create_task(_send_loop(websocket, session, client))
        _, pending = await asyncio.wait({recv_task, send_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    except Exception:  # noqa: BLE001 - disconnect during handshake, etc.
        pass
    finally:
        session.remove_client(client)
        try:
            await websocket.close()
        except Exception:  # noqa: BLE001
            pass


async def _recv_loop(websocket: WebSocket, session) -> None:
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
        text = message.get("text")
        if text is not None:
            try:
                payload = json.loads(text)
            except (json.JSONDecodeError, ValueError):
                continue
            kind = payload.get("type")
            if kind == "stdin":
                session.write_stdin(str(payload.get("data", "")).encode("utf-8"))
            elif kind == "resize":
                try:
                    session.resize(int(payload.get("cols", 80)), int(payload.get("rows", 24)))
                except (TypeError, ValueError):
                    pass
            continue
        data = message.get("bytes")
        if data is not None:
            session.write_stdin(data)


async def _send_loop(websocket: WebSocket, session, client: TerminalClient) -> None:
    notified_end = False
    while True:
        if client.need_resync:
            # Clear the flag and capture the snapshot in ONE synchronous step (no
            # await between) so any feed()/offer() that races in afterwards sees
            # need_resync=False and enqueues normally — its bytes are then sent
            # after the snapshot instead of being dropped.
            client.need_resync = False
            snap = session.snapshot()
            await websocket.send_bytes(snap)
            continue
        try:
            first = await asyncio.wait_for(client.queue.get(), timeout=0.5)
        except asyncio.TimeoutError:
            if not notified_end and session.status in TERMINAL_STATUSES:
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "status",
                            "status": session.status.value,
                            "exit_code": session.exit_code,
                            "pr_url": session.pr_url,
                        }
                    )
                )
                notified_end = True
            continue
        # Coalesce a burst into one frame to reduce overhead.
        buf = bytearray(first)
        await asyncio.sleep(_COALESCE_S)
        try:
            while len(buf) < _MAX_FRAME:
                buf.extend(client.queue.get_nowait())
        except asyncio.QueueEmpty:
            pass
        await websocket.send_bytes(bytes(buf))
