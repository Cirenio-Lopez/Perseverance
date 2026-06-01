"""Generate the per-session Claude Code config (mcp.json, settings.json, trust).

Everything Claude Code needs for an autonomous-but-prompt-safe run is written
fresh per session under the session's workspace + isolated HOME. Credentials are
referenced via ${VAR} expansion (resolved from the claude process env we set in
spawn_env), never written as literals.
"""

from __future__ import annotations

import json
import os
import shlex

from app.core.config import Settings

_AGENT_DIR = os.path.dirname(__file__)
CONTRACT_PATH = os.path.join(_AGENT_DIR, "contract.txt")
STOP_HOOK = os.path.join(_AGENT_DIR, "hooks", "stop_sentinel.sh")
GUARD_HOOK = os.path.join(_AGENT_DIR, "hooks", "pretooluse_guard.py")

# Common autonomous-path commands. Anything NOT listed simply prompts in the
# streamed terminal (the human is watching) — so this need not be exhaustive.
_ALLOW = [
    "mcp__jira",
    "mcp__bitbucket",
    "Read",
    "Edit",
    "Write",
    "Bash(git status:*)",
    "Bash(git diff:*)",
    "Bash(git log:*)",
    "Bash(git show:*)",
    "Bash(git rev-parse:*)",
    "Bash(git branch:*)",
    "Bash(git checkout:*)",
    "Bash(git switch:*)",
    "Bash(git add:*)",
    "Bash(git restore:*)",
    "Bash(git stash:*)",
    "Bash(git commit:*)",
    "Bash(git fetch:*)",
    "Bash(git merge:*)",
    "Bash(git rebase:*)",
    "Bash(git config:*)",
    "Bash(ls:*)",
    "Bash(cat:*)",
    "Bash(head:*)",
    "Bash(tail:*)",
    "Bash(grep:*)",
    "Bash(rg:*)",
    "Bash(find:*)",
    "Bash(pwd)",
    "Bash(npm:*)",
    "Bash(npx:*)",
    "Bash(yarn:*)",
    "Bash(pnpm:*)",
    "Bash(node:*)",
    "Bash(python:*)",
    "Bash(python3:*)",
    "Bash(pip:*)",
    "Bash(pip3:*)",
    "Bash(pytest:*)",
    "Bash(mvn:*)",
    "Bash(gradle:*)",
    "Bash(./gradlew:*)",
    "Bash(make:*)",
    "Bash(go:*)",
    "Bash(cargo:*)",
    "Bash(dotnet:*)",
    "Bash(mkdir:*)",
]

# Hard denials regardless of mode (push is owned by the backend; protect secrets/.git).
_DENY = [
    "Bash(git push)",
    "Bash(git push:*)",
    "Bash(env)",
    "Bash(printenv:*)",
    "Bash(printenv)",
    "Bash(export:*)",
    "Read(./.env)",
    "Read(**/.env)",
    "Read(**/.env.*)",
    "Read(**/mcp.json)",  # the per-session MCP config carries credentials
    "Edit(.git/**)",
    "Write(.git/**)",
]


def mcp_config_path(home_dir: str) -> str:
    # Lives under HOME, NOT the agent's workspace cwd, so it is not in the tree
    # the agent reads while working. It contains real credentials (see below).
    return os.path.join(home_dir, "mcp.json")


def settings_path(home_dir: str) -> str:
    return os.path.join(home_dir, ".claude", "settings.json")


def _credential_env(prefix: str, settings: Settings) -> dict[str, str]:
    """Resolve the forwarded credential vars to their LITERAL values.

    We write the real values into the per-session mcp.json (read by Claude Code
    only to launch the MCP child) rather than relying on ${VAR} expansion from the
    claude process env — that keeps the credentials OUT of the agent's own
    environment. (mcp.json is under HOME and denied to the Read tool.)
    """
    return dict(settings.forwarded_env(prefix))


def _write_mcp_json(settings: Settings, path: str) -> None:
    data = {
        "mcpServers": {
            "jira": {
                "type": "stdio",
                "command": settings.mcp_jira_command,
                "args": shlex.split(settings.mcp_jira_args),
                "timeout": 600000,
                "env": _credential_env(settings.mcp_jira_env_prefix, settings),
            },
            "bitbucket": {
                "type": "stdio",
                "command": settings.mcp_bitbucket_command,
                "args": shlex.split(settings.mcp_bitbucket_args),
                "timeout": 600000,
                "env": _credential_env(settings.mcp_bitbucket_env_prefix, settings),
            },
        }
    }
    # Restrict the file mode since it now holds secrets (best-effort on POSIX).
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _write_settings_json(settings: Settings, path: str) -> None:
    data = {
        "permissions": {
            "defaultMode": "acceptEdits",
            "allow": _ALLOW,
            "deny": _DENY,
        },
        "hooks": {
            "Stop": [{"hooks": [{"type": "command", "command": STOP_HOOK}]}],
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": f"python3 {GUARD_HOOK}"}],
                }
            ],
        },
    }
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)


def _write_claude_state(path: str, workspace_dir: str) -> None:
    """Pre-seed app state so the per-session run skips first-run/trust prompts.

    Field names are best-effort across Claude Code versions; extra keys are
    harmless. The key win is marking the workspace as trusted.
    """
    data = {
        "hasCompletedOnboarding": True,
        "projects": {
            workspace_dir: {
                "hasTrustDialogAccepted": True,
                "hasCompletedProjectOnboarding": True,
                "allowedTools": [],
            }
        },
    }
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)


def write_session_config(*, settings: Settings, workspace_dir: str, home_dir: str) -> None:
    claude_dir = os.path.join(home_dir, ".claude")
    os.makedirs(claude_dir, exist_ok=True)
    os.makedirs(os.path.join(workspace_dir, ".perseverance"), exist_ok=True)
    _write_mcp_json(settings, mcp_config_path(home_dir))
    _write_settings_json(settings, settings_path(home_dir))
    _write_claude_state(os.path.join(home_dir, ".claude.json"), workspace_dir)
