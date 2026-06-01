"""Backend-owned delivery: push + open PR(s) + update Jira from a manifest.

Triggered when Claude writes `.perseverance/delivery.json`. Keeping push/PR/Jira
writes in the backend means the Bitbucket token never enters Claude's context or
the terminal, and we don't need a fragile mid-turn handshake — Claude just commits
and writes the manifest.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from app.core.config import Settings
from app.core.telemetry import get_logger
from app.git.push import current_branch, push_branch
from app.mcp.pool import McpPool

log = get_logger("perseverance.delivery")

# The backend holds the real git token, so the protected-branch invariant must be
# enforced HERE (not only in the agent-side PreToolUse hook): only push feature
# branches, never main/master/develop/release. The PR *target* may be develop/etc.
_PROTECTED = {"main", "master", "develop", "release", "hotfix", "trunk"}
_FEATURE_RE = re.compile(r"^[A-Za-z0-9._\-/]+$")


def _is_safe_source_branch(branch: str) -> bool:
    if not branch or not _FEATURE_RE.match(branch):
        return False
    leaf = branch.rsplit("/", 1)[-1].lower()
    return leaf not in _PROTECTED and branch.lower() not in _PROTECTED


def _extract_pr_url(pr: Any) -> str | None:
    if isinstance(pr, dict):
        links = pr.get("links")
        if isinstance(links, dict):
            html = links.get("html") or links.get("self")
            if isinstance(html, dict) and html.get("href"):
                return html["href"]
            if isinstance(html, list) and html and isinstance(html[0], dict):
                return html[0].get("href")
        for key in ("url", "html_url", "href", "web_url"):
            if isinstance(pr.get(key), str):
                return pr[key]
    return None


async def run_delivery(settings: Settings, pool: McpPool, session) -> dict[str, Any]:
    with open(session.manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    repos = manifest.get("repos") or []
    default_target = session.repos[0].resolved_branch if session.repos else "develop"
    target = manifest.get("targetBranch") or default_target
    summary = manifest.get("summary", "")

    pr_urls: list[str] = []
    for entry in repos:
        slug = entry.get("repoSlug") or entry.get("repo_slug")
        if not slug:
            continue
        repo_dir = os.path.join(session.workspace_dir, slug)
        branch = entry.get("branch") or await current_branch(settings, repo_dir)
        title = entry.get("title") or f"{session.issue_key}: {summary[:60]}"
        description = entry.get("description") or summary

        # Refuse to push the working tree onto a protected branch, regardless of
        # what the (model-authored) manifest asked for.
        if not _is_safe_source_branch(branch):
            log.warning("refusing non-feature source branch", extra={"repo": slug, "branch": branch})
            session.feed_text(
                f"\r\n\x1b[31m[perseverance] delivery refused for {slug}: source branch "
                f"'{branch}' is not an allowed feature branch (protected names are blocked)."
                f"\x1b[0m\r\n"
            )
            continue

        await push_branch(settings, repo_dir, branch)
        try:
            pr = await pool.bitbucket_create_pull_request(slug, title, description, branch, target)
            url = _extract_pr_url(pr)
            if url:
                pr_urls.append(url)
        except Exception as exc:  # noqa: BLE001
            log.warning("create_pull_request failed", extra={"repo": slug, "error": str(exc)})

    # Update Jira (best-effort).
    comment = summary or f"Perseverance completed work for {session.issue_key}."
    if pr_urls:
        comment += "\n\nPull request(s):\n" + "\n".join(f"- {u}" for u in pr_urls)
    try:
        await pool.jira_add_comment(session.issue_key, comment)
    except Exception as exc:  # noqa: BLE001
        log.warning("jira add_comment failed", extra={"error": str(exc)})

    transition = manifest.get("jiraTransition")
    if transition:
        try:
            await pool.jira_transition(session.issue_key, transition)
        except Exception as exc:  # noqa: BLE001
            log.warning("jira transition failed", extra={"error": str(exc)})

    return {"pr_urls": pr_urls}
