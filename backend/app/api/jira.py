"""Jira REST proxy — populates the story picker + fuels the initial prompt.

Calls the jira-mcp server (via the control-plane pool) and adapts the result.
Adjust `_to_summary` / `_to_issue` if your server's field shape differs.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api._adapt import adf_to_text, as_list, first, name_of
from app.core.config import Settings
from app.core.models import JiraComment, JiraIssue, JiraIssueSummary
from app.deps import get_settings

router = APIRouter()


def _fields(item: dict) -> dict:
    f = item.get("fields")
    return f if isinstance(f, dict) else item


def _to_summary(item: dict) -> JiraIssueSummary:
    f = _fields(item)
    return JiraIssueSummary(
        key=first(item, "key", "issueKey", "id", default="?"),
        summary=first(f, "summary", default="") or "",
        status=name_of(first(f, "status")),
        issue_type=name_of(first(f, "issuetype", "issueType", "type")),
        assignee=name_of(first(f, "assignee")),
    )


def _to_comments(f: dict) -> list[JiraComment]:
    raw = first(f, "comment", "comments", default=[])
    if isinstance(raw, dict):
        raw = raw.get("comments", [])
    out: list[JiraComment] = []
    for c in raw or []:
        if not isinstance(c, dict):
            continue
        out.append(
            JiraComment(
                author=name_of(first(c, "author", "updateAuthor")),
                body=adf_to_text(first(c, "body", "renderedBody", default="")),
                created=first(c, "created", "createdDate"),
            )
        )
    return out


def _to_issue(item: dict) -> JiraIssue:
    f = _fields(item)
    summary = _to_summary(item)
    return JiraIssue(
        **summary.model_dump(),
        description=adf_to_text(first(f, "description", default="")),
        comments=_to_comments(f),
    )


def adapt_issue(raw: object) -> JiraIssue | None:
    """Coerce a raw jira-mcp get_issue result into a JiraIssue (used by the manager)."""
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if not isinstance(raw, dict):
        return None
    return _to_issue(raw)


@router.get("/issues", response_model=list[JiraIssueSummary])
async def search_issues(
    request: Request,
    jql: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    settings: Settings = Depends(get_settings),
) -> list[JiraIssueSummary]:
    pool = request.app.state.pool
    if not jql:
        jql = (
            f"project = {settings.jira_project_key} ORDER BY updated DESC"
            if settings.jira_project_key
            else "ORDER BY updated DESC"
        )
    try:
        raw = await pool.jira_search(jql, limit)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"jira-mcp search failed: {exc}") from exc
    items = as_list(raw)
    return [_to_summary(i) for i in items if isinstance(i, dict)][:limit]


@router.get("/issues/{issue_key}", response_model=JiraIssue)
async def get_issue(
    request: Request,
    issue_key: str,
) -> JiraIssue:
    pool = request.app.state.pool
    try:
        raw = await pool.jira_get_issue(issue_key)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"jira-mcp get_issue failed: {exc}") from exc
    issue = adapt_issue(raw)
    if issue is None:
        raise HTTPException(status_code=404, detail=f"Issue {issue_key} not found")
    return issue
