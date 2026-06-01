// Mirrors the backend DTOs (app/core/models.py).

export interface JiraIssueSummary {
  key: string;
  summary: string;
  status?: string | null;
  issuetype?: string | null;
  assignee?: string | null;
}

export interface JiraComment {
  author?: string | null;
  body: string;
  created?: string | null;
}

export interface JiraIssue extends JiraIssueSummary {
  description: string;
  comments: JiraComment[];
}

export interface Repo {
  slug: string;
  name: string;
  workspace?: string | null;
  project?: string | null;
  clone_url?: string | null;
}

export interface Branch {
  name: string;
  is_default: boolean;
}

export interface BranchList {
  branches: Branch[];
  suggested?: string | null;
}

export interface RepoSelection {
  repo_slug: string;
  clone_url: string;
  branch?: string | null;
  build_command?: string | null;
}

export interface SessionCreateRequest {
  issue_key: string;
  extra_context: string;
  prompt_context: string;
  repos: RepoSelection[];
}

export type SessionStatus =
  | "creating"
  | "resolving"
  | "cloning"
  | "proxy_check"
  | "spawning"
  | "running"
  | "completed"
  | "failed"
  | "terminated";

export interface RepoState {
  repo_slug: string;
  requested_branch?: string | null;
  resolved_branch?: string | null;
}

export interface SessionInfo {
  session_id: string;
  status: SessionStatus;
  issue_key: string;
  repos: RepoState[];
  ws_url?: string | null;
  pr_url?: string | null;
  cost_usd?: number | null;
  created_at: number;
  last_active: number;
  exit_code?: number | null;
  error?: string | null;
}

// One row in the repo+branch picker (UI state).
export interface RepoChoice {
  repo: Repo;
  branch: string;
  buildCommand: string;
}
