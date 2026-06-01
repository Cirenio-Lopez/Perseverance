"""Branch resolution + shallow clone with token-free remotes."""

from __future__ import annotations

import os

from app.core.config import Settings
from app.core.telemetry import get_logger
from app.git.runner import run_git, token_free, with_token

log = get_logger("perseverance.git.clone")


async def _remote_heads(settings: Settings, authed_url: str) -> set[str]:
    _, out, _ = await run_git(settings.git_bin, ["ls-remote", "--heads", authed_url], timeout=60)
    heads: set[str] = set()
    for line in out.splitlines():
        ref = line.split("\t")[-1].strip()
        if ref.startswith("refs/heads/"):
            heads.add(ref[len("refs/heads/"):])
    return heads


async def _default_branch(settings: Settings, authed_url: str) -> str | None:
    code, out, _ = await run_git(
        settings.git_bin, ["ls-remote", "--symref", authed_url, "HEAD"], timeout=60, check=False
    )
    for line in out.splitlines():
        # "ref: refs/heads/main\tHEAD"
        if line.startswith("ref:"):
            ref = line.split()[1]
            if ref.startswith("refs/heads/"):
                return ref[len("refs/heads/"):]
    return None


async def resolve_branch(settings: Settings, clone_url: str, requested: str | None) -> str:
    """Pick the branch to clone: requested -> develop -> master -> remote default."""
    authed = with_token(clone_url, settings.git_http_username, settings.git_token)
    heads = await _remote_heads(settings, authed)
    if requested and requested in heads:
        return requested
    if "develop" in heads:
        return "develop"
    if "master" in heads:
        return "master"
    default = await _default_branch(settings, authed)
    if default and default in heads:
        return default
    if heads:
        return sorted(heads)[0]
    raise RuntimeError(f"No branches found on remote for {token_free(clone_url)}")


async def clone_repo(settings: Settings, clone_url: str, dest: str, branch: str) -> None:
    """Shallow single-branch clone, then rewrite the remote token-free + set identity."""
    authed = with_token(clone_url, settings.git_http_username, settings.git_token)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    await run_git(
        settings.git_bin,
        ["clone", "--depth", "1", "--single-branch", "--branch", branch, authed, dest],
        timeout=600,
    )
    # Never leave the token in the stored remote.
    await run_git(settings.git_bin, ["remote", "set-url", "origin", token_free(clone_url)], cwd=dest)
    await run_git(settings.git_bin, ["config", "user.name", settings.git_author_name], cwd=dest)
    await run_git(settings.git_bin, ["config", "user.email", settings.git_author_email], cwd=dest)
    log.info("cloned repo", extra={"branch": branch, "dest": dest})
