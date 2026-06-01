import { useEffect, useRef, useState } from "react";
import type { Terminal } from "@xterm/xterm";
import { terminalWsUrl } from "../api/client";

export type WsStatus = "connecting" | "open" | "closed" | "ended";

const TERMINAL_STATUSES = new Set(["completed", "failed", "terminated"]);
const MAX_RETRIES = 8;
const MAX_PENDING = 1000;
const STABLE_MS = 3000;

/**
 * Bridges an xterm Terminal to the backend PTY WebSocket:
 *  - incoming BINARY -> term.write(Uint8Array)
 *  - incoming TEXT    -> JSON control events (status/error)
 *  - term.onData / onResize -> {stdin}/{resize}, buffered while reconnecting
 *  - reconnect-with-backoff, capped, and stops on a terminal/not-found session.
 */
export function useTerminalSocket(sessionId: string | null, term: Terminal | null): WsStatus {
  const [status, setStatus] = useState<WsStatus>("closed");
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!sessionId || !term) return;

    let closedByUs = false;
    let done = false; // session is gone/terminal — stop reconnecting
    let retry = 0;
    let reconnectTimer: number | undefined;
    let stableTimer: number | undefined;
    const pending: string[] = [];

    const send = (obj: unknown) => {
      const payload = JSON.stringify(obj);
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(payload);
      } else if (pending.length < MAX_PENDING) {
        pending.push(payload); // flushed on (re)connect so approval keystrokes aren't lost
      }
    };

    const connect = () => {
      setStatus("connecting");
      const ws = new WebSocket(terminalWsUrl(sessionId));
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        setStatus("open");
        ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
        while (pending.length) ws.send(pending.shift()!);
        // Only treat the connection as "good" (reset backoff) once it stays up a while.
        stableTimer = window.setTimeout(() => {
          retry = 0;
        }, STABLE_MS);
      };

      ws.onmessage = (ev: MessageEvent) => {
        if (typeof ev.data === "string") {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === "status" && TERMINAL_STATUSES.has(msg.status)) {
              done = true;
            } else if (msg.type === "error") {
              if (msg.message === "session not found") done = true;
              term.write(`\r\n\x1b[31m[error] ${msg.message}\x1b[0m\r\n`);
            }
          } catch {
            /* ignore non-JSON */
          }
          return;
        }
        term.write(new Uint8Array(ev.data as ArrayBuffer));
      };

      ws.onclose = () => {
        if (stableTimer) {
          window.clearTimeout(stableTimer);
          stableTimer = undefined;
        }
        if (closedByUs || done) {
          setStatus(done ? "ended" : "closed");
          return;
        }
        if (retry >= MAX_RETRIES) {
          setStatus("ended");
          return;
        }
        setStatus("closed");
        const delay = Math.min(1000 * 2 ** retry, 10000); // retry starts at 0 -> ~1s first
        retry += 1;
        reconnectTimer = window.setTimeout(connect, delay);
      };

      ws.onerror = () => {
        try {
          ws.close();
        } catch {
          /* ignore */
        }
      };
    };

    const dataDisp = term.onData((d) => send({ type: "stdin", data: d }));
    const resizeDisp = term.onResize(({ cols, rows }) => send({ type: "resize", cols, rows }));
    connect();

    return () => {
      closedByUs = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (stableTimer) window.clearTimeout(stableTimer);
      dataDisp.dispose();
      resizeDisp.dispose();
      const ws = wsRef.current;
      wsRef.current = null;
      if (ws) {
        try {
          ws.close();
        } catch {
          /* ignore */
        }
      }
    };
  }, [sessionId, term]);

  return status;
}
