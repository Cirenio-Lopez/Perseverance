import type {
  BranchList,
  JiraIssue,
  JiraIssueSummary,
  Repo,
  SessionCreateRequest,
  SessionInfo,
} from "../types";

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    headers: { "content-type": "application/json" },
    ...init,
  });
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = body.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}

export const api = {
  searchIssues(jql?: string, limit = 25): Promise<JiraIssueSummary[]> {
    const params = new URLSearchParams();
    if (jql) params.set("jql", jql);
    params.set("limit", String(limit));
    return http(`/api/jira/issues?${params.toString()}`);
  },
  getIssue(key: string): Promise<JiraIssue> {
    return http(`/api/jira/issues/${encodeURIComponent(key)}`);
  },
  listRepos(query?: string): Promise<Repo[]> {
    const params = new URLSearchParams();
    if (query) params.set("query", query);
    return http(`/api/bitbucket/repos?${params.toString()}`);
  },
  listBranches(slug: string): Promise<BranchList> {
    return http(`/api/bitbucket/repos/${encodeURIComponent(slug)}/branches`);
  },
  createSession(body: SessionCreateRequest): Promise<SessionInfo> {
    return http(`/api/sessions`, { method: "POST", body: JSON.stringify(body) });
  },
  listSessions(): Promise<SessionInfo[]> {
    return http(`/api/sessions`);
  },
  getSession(id: string): Promise<SessionInfo> {
    return http(`/api/sessions/${id}`);
  },
  stopSession(id: string): Promise<SessionInfo> {
    return http(`/api/sessions/${id}/stop`, { method: "POST" });
  },
  deleteSession(id: string): Promise<void> {
    return http(`/api/sessions/${id}`, { method: "DELETE" });
  },
};

export function terminalWsUrl(sessionId: string): string {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/api/sessions/${sessionId}/terminal`;
}
