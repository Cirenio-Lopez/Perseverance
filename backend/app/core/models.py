"""Pydantic DTOs shared across the REST + WebSocket API."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SessionStatus(str, Enum):
    CREATING = "creating"
    RESOLVING = "resolving"
    CLONING = "cloning"
    PROXY_CHECK = "proxy_check"
    SPAWNING = "spawning"
    RUNNING = "running"  # ANALYZING / AWAITING_APPROVAL / IMPLEMENTING / ... (Claude is live)
    COMPLETED = "completed"
    FAILED = "failed"
    TERMINATED = "terminated"


TERMINAL_STATUSES = {SessionStatus.COMPLETED, SessionStatus.FAILED, SessionStatus.TERMINATED}


# ---------- Jira ----------
class JiraComment(BaseModel):
    author: str | None = None
    body: str = ""
    created: str | None = None


class JiraIssueSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    key: str
    summary: str = ""
    status: str | None = None
    issue_type: str | None = Field(default=None, alias="issuetype")
    assignee: str | None = None


class JiraIssue(JiraIssueSummary):
    description: str = ""
    comments: list[JiraComment] = Field(default_factory=list)


# ---------- Bitbucket ----------
class Repo(BaseModel):
    slug: str
    name: str = ""
    workspace: str | None = None
    project: str | None = None
    clone_url: str | None = None


class Branch(BaseModel):
    name: str
    is_default: bool = False


class BranchList(BaseModel):
    branches: list[Branch] = Field(default_factory=list)
    suggested: str | None = None


# ---------- Sessions ----------
class RepoSelection(BaseModel):
    repo_slug: str
    clone_url: str
    branch: str | None = None
    build_command: str | None = None


class SessionCreateRequest(BaseModel):
    issue_key: str
    extra_context: str = ""
    prompt_context: str = ""
    repos: list[RepoSelection] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_repo_slugs(self) -> "SessionCreateRequest":
        slugs = [r.repo_slug for r in self.repos]
        dupes = sorted({s for s in slugs if slugs.count(s) > 1})
        if dupes:
            raise ValueError(f"duplicate repo_slug(s): {dupes}")
        return self


class RepoState(BaseModel):
    repo_slug: str
    requested_branch: str | None = None
    resolved_branch: str | None = None


class SessionInfo(BaseModel):
    session_id: str
    status: SessionStatus
    issue_key: str
    repos: list[RepoState] = Field(default_factory=list)
    ws_url: str | None = None
    pr_url: str | None = None
    cost_usd: float | None = None
    created_at: float
    last_active: float
    exit_code: int | None = None
    error: str | None = None
