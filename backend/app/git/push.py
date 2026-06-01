"""Backend-owned push using a one-shot GIT_ASKPASS (token stays out of config)."""

from __future__ import annotations

import os
import stat
import tempfile

from app.core.config import Settings
from app.core.telemetry import get_logger
from app.git.runner import run_git

log = get_logger("perseverance.git.push")

_ASKPASS = """#!/bin/sh
case "$1" in
  Username*) printf '%s' "$GIT_HTTP_USERNAME" ;;
  *) printf '%s' "$GIT_HTTP_TOKEN" ;;
esac
"""


async def push_branch(settings: Settings, repo_dir: str, branch: str) -> None:
    """Push `branch` to origin. The remote stays token-free; creds come via askpass env."""
    fd, askpass_path = tempfile.mkstemp(prefix="askpass-", suffix=".sh")
    try:
        with os.fdopen(fd, "w", newline="\n") as f:
            f.write(_ASKPASS)
        os.chmod(askpass_path, stat.S_IRWXU)  # 0700
        env = {
            **os.environ,
            "GIT_ASKPASS": askpass_path,
            "GIT_HTTP_USERNAME": settings.git_http_username,
            "GIT_HTTP_TOKEN": settings.git_token,
            "GIT_TERMINAL_PROMPT": "0",
        }
        await run_git(
            settings.git_bin,
            ["push", "--set-upstream", "origin", f"HEAD:{branch}"],
            cwd=repo_dir,
            env=env,
            timeout=300,
        )
        log.info("pushed branch", extra={"branch": branch, "repo_dir": repo_dir})
    finally:
        try:
            os.remove(askpass_path)
        except OSError:
            pass


async def current_branch(settings: Settings, repo_dir: str) -> str:
    _, out, _ = await run_git(
        settings.git_bin, ["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir, check=False
    )
    return out.strip()
