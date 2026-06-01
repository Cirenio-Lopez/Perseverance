import { useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { useTerminalSocket } from "../../hooks/useTerminalSocket";

export function TerminalView({ sessionId }: { sessionId: string }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [term, setTerm] = useState<XTerm | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    const t = new XTerm({
      convertEol: false,
      fontFamily: 'Menlo, Consolas, "DejaVu Sans Mono", monospace',
      fontSize: 13,
      cursorBlink: true,
      scrollback: 10000,
      theme: { background: "#0b0e14", foreground: "#c9d1d9" },
    });
    const fit = new FitAddon();
    t.loadAddon(fit);
    t.open(containerRef.current);
    try {
      fit.fit();
    } catch {
      /* container not measured yet */
    }
    setTerm(t);

    let raf = 0;
    const ro = new ResizeObserver(() => {
      window.cancelAnimationFrame(raf);
      raf = window.requestAnimationFrame(() => {
        try {
          fit.fit();
        } catch {
          /* ignore */
        }
      });
    });
    ro.observe(containerRef.current);

    return () => {
      window.cancelAnimationFrame(raf);
      ro.disconnect();
      t.dispose();
      setTerm(null);
    };
  }, []);

  const status = useTerminalSocket(sessionId, term);

  return (
    <div className="terminal-wrap">
      <div className={`terminal-status status-${status}`}>socket: {status}</div>
      <div className="terminal-host" ref={containerRef} />
    </div>
  );
}
