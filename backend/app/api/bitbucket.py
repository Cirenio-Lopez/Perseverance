"""Bitbucket REST proxy — populates the repo + branch pickers.

Calls bitbucket-mcp (via the pool) and adapts the result. `suggested` follows
the product rule: prefer `develop`, else `master`, else the repo default, else
the first branch. Adjust `_to_repo` / `_to_branch` for your server's shape.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.api._adapt import as_list, first, name_of
from app.core.models import Branch, BranchList, Repo

router = APIRouter()


def _clone_url(item: dict) -> str | None:
    # Bitbucket "links.clone": [{"href": "...", "name": "https"}]
    links = item.get("links")
    if isinstance(links, dict):
        clone = links.get("clone")
        if isinstance(clone, list):
            https = next((c for c in clone if isinstance(c, dict) and c.get("name") == "https"), None)
            chosen = https or (clone[0] if clone else None)
            if isinstance(chosen, dict) and chosen.get("href"):
                return chosen["href"]
    return first(item, "clone_url", "cloneUrl", "href", "url")


def _to_repo(item: dict) -> Repo:
    slug = first(item, "slug", "name", "key", default="?")
    project = item.get("project")
    return Repo(
        slug=slug,
        name=first(item, "name", default=slug) or slug,
        workspace=name_of(first(item, "workspace")),
        project=name_of(project) if project is not None else None,
        clone_url=_clone_url(item),
    )


def _branch_name(item: dict) -> str:
    # Bitbucket Server uses displayId / id="refs/heads/x"; Cloud uses name.
    name = first(item, "name", "displayId")
    if not name:
        rid = first(item, "id", default="")
        name = rid.rsplit("/", 1)[-1] if isinstance(rid, str) else ""
    return name or "?"


def _to_branch(item: dict) -> Branch:
    return Branch(
        name=_branch_name(item),
        is_default=bool(first(item, "isDefault", "is_default", "default", default=False)),
    )


def _suggested(branches: list[Branch]) -> str | None:
    names = {b.name for b in branches}
    if "develop" in names:
        return "develop"
    if "master" in names:
        return "master"
    default = next((b.name for b in branches if b.is_default), None)
    if default:
        return default
    return branches[0].name if branches else None


@router.get("/repos", response_model=list[Repo])
async def list_repos(
    request: Request,
    query: str | None = Query(default=None),
) -> list[Repo]:
    pool = request.app.state.pool
    try:
        raw = await pool.bitbucket_list_repos(query)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"bitbucket-mcp list_repositories failed: {exc}") from exc
    repos = [_to_repo(i) for i in as_list(raw) if isinstance(i, dict)]
    if query:  # client-side filter in case the server ignored the query arg
        q = query.lower()
        repos = [r for r in repos if q in r.slug.lower() or q in (r.name or "").lower()]
    return repos


@router.get("/repos/{repo_slug}/branches", response_model=BranchList)
async def list_branches(
    request: Request,
    repo_slug: str,
) -> BranchList:
    pool = request.app.state.pool
    try:
        raw = await pool.bitbucket_list_branches(repo_slug)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"bitbucket-mcp list_branches failed: {exc}") from exc
    branches = [_to_branch(i) for i in as_list(raw, keys=("values", "branches", "results")) if isinstance(i, dict)]
    return BranchList(branches=branches, suggested=_suggested(branches))
