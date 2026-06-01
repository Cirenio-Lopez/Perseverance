"""Small async wrapper around the `git` CLI, plus token URL helpers.

The backend owns clone + push so the Bitbucket token never lands in a remote URL
that Claude could read or in the streamed terminal. Tokens are injected only
transiently (clone) or via a one-shot GIT_ASKPASS env (push); remotes are always
stored token-free.
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import quote, urlparse, urlunparse

from app.core.telemetry import get_logger

log = get_logger("perseverance.git")

# Strips `//user:secret@` userinfo from any URL so a token embedded in an arg or
# echoed in stderr can never reach the exception message / logs / REST responses.
_CRED_RE = re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@")


def scrub_credentials(text: str) -> str:
    return _CRED_RE.sub(r"\1", text)


class GitError(RuntimeError):
    def __init__(self, args: list[str], code: int, stderr: str) -> None:
        safe_args = [scrub_credentials(a) for a in args]
        super().__init__(
            f"git {' '.join(safe_args)} failed ({code}): {scrub_credentials(stderr).strip()[:500]}"
        )
        self.code = code
        self.stderr = scrub_credentials(stderr)


async def run_git(
    git_bin: str,
    args: list[str],
    *,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 300.0,
    check: bool = True,
) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        git_bin, *args,
        cwd=cwd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise GitError(args, -1, "timed out") from None
    out, err = out_b.decode(errors="replace"), err_b.decode(errors="replace")
    if check and proc.returncode != 0:
        raise GitError(args, proc.returncode or -1, err)
    return proc.returncode or 0, out, err


def with_token(clone_url: str, username: str, token: str) -> str:
    """Return an https URL with credentials embedded (used transiently only)."""
    if not token or not clone_url.lower().startswith("http"):
        return clone_url
    parsed = urlparse(clone_url)
    netloc_host = parsed.netloc.rsplit("@", 1)[-1]  # drop any existing userinfo
    userinfo = f"{quote(username, safe='')}:{quote(token, safe='')}"
    return urlunparse(parsed._replace(netloc=f"{userinfo}@{netloc_host}"))


def token_free(clone_url: str) -> str:
    """Strip any embedded credentials from an https URL."""
    if not clone_url.lower().startswith("http"):
        return clone_url
    parsed = urlparse(clone_url)
    netloc_host = parsed.netloc.rsplit("@", 1)[-1]
    return urlunparse(parsed._replace(netloc=netloc_host))
