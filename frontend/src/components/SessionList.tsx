import type { SessionInfo } from "../types";

export function SessionList({
  sessions,
  activeId,
  onOpen,
  onNew,
}: {
  sessions: SessionInfo[];
  activeId: string | null;
  onOpen: (id: string) => void;
  onNew: () => void;
}) {
  return (
    <aside className="sidebar">
      <button className="primary block" onClick={onNew}>
        + New session
      </button>
      <h3>Sessions</h3>
      {sessions.length === 0 && <p className="muted">No sessions yet.</p>}
      <ul className="session-list">
        {sessions.map((s) => (
          <li
            key={s.session_id}
            className={s.session_id === activeId ? "active" : ""}
            onClick={() => onOpen(s.session_id)}
          >
            <div className="session-key">{s.issue_key}</div>
            <div className={`session-status status-${s.status}`}>{s.status}</div>
            {s.pr_url && (
              <a href={s.pr_url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
                PR ↗
              </a>
            )}
          </li>
        ))}
      </ul>
    </aside>
  );
}
