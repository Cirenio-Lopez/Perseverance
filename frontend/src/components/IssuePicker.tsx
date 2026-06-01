import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { JiraIssueSummary } from "../types";

export function IssuePicker({
  selectedKey,
  onPick,
}: {
  selectedKey?: string;
  onPick: (issue: JiraIssueSummary) => void;
}) {
  const [jql, setJql] = useState("");
  const [issues, setIssues] = useState<JiraIssueSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const search = async () => {
    setLoading(true);
    setError(null);
    try {
      setIssues(await api.searchIssues(jql || undefined));
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void search();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <section className="step">
      <h2>1 · Pick a Jira story</h2>
      <div className="row">
        <input
          className="grow"
          placeholder="JQL (optional, e.g. assignee = currentUser() AND status = 'To Do')"
          value={jql}
          onChange={(e) => setJql(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && search()}
        />
        <button onClick={search} disabled={loading}>
          {loading ? "Searching…" : "Search"}
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      <ul className="list">
        {issues.map((issue) => (
          <li
            key={issue.key}
            className={issue.key === selectedKey ? "selected" : ""}
            onClick={() => onPick(issue)}
          >
            <span className="key">{issue.key}</span>
            <span className="summary">{issue.summary}</span>
            {issue.issuetype && <span className="badge">{issue.issuetype}</span>}
            {issue.status && <span className="badge">{issue.status}</span>}
            {issue.assignee && <span className="muted assignee">{issue.assignee}</span>}
          </li>
        ))}
        {!loading && issues.length === 0 && <li className="muted">No issues found.</li>}
      </ul>
    </section>
  );
}
