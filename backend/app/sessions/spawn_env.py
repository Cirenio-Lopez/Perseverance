"""Per-session environment + `claude` argv construction.

Two verified-critical properties:
  1. Per-session HOME (prevents ~/.claude.json corruption across concurrent sessions).
  2. The Jira/Bitbucket/git CREDENTIALS are NOT placed in the claude process env.
     If they were, the agent's own Bash tool could trivially read them
     (`cat /proc/self/environ`, `python -c 'import os;print(os.environ)'`) and they
     would be inherited by every build subprocess the agent spawns. Instead the
     per-session mcp.json carries the credentials directly to the MCP child
     processes (see config_writer). We start from a MINIMAL base env, not the full
     backend environment.

Residual: ANTHROPIC_AUTH_TOKEN (the LiteLLM key) must stay in claude's env because
claude needs it to reach the proxy; it is the only sensitive value the agent can
still read. True multi-tenant isolation is the task-per-session prod seam.
"""

from __future__ import annotations

import os

from app.agent.config_writer import CONTRACT_PATH, mcp_config_path, settings_path
from app.core.config import Settings

# Non-secret host vars worth passing through so git/build toolchains work.
_PASSTHROUGH = (
    "PATH", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "TMPDIR", "TZ",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
    "SystemRoot", "PATHEXT", "USERPROFILE", "APPDATA",  # Windows dev only
)


def build_session_env(
    settings: Settings, *, home_dir: str, workspace_dir: str, sentinel_path: str
) -> dict[str, str]:
    # Minimal base — explicitly NOT dict(os.environ). No JIRA_/BITBUCKET_/GIT_/
    # LITELLM_ secrets leak into the agent's environment this way.
    env = {k: os.environ[k] for k in _PASSTHROUGH if k in os.environ}

    env.update(
        {
            "HOME": home_dir,
            "CLAUDE_CONFIG_DIR": os.path.join(home_dir, ".claude"),
            "ANTHROPIC_BASE_URL": settings.anthropic_base_url,
            "ANTHROPIC_AUTH_TOKEN": settings.auth_token,
            "ANTHROPIC_MODEL": settings.anthropic_model,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": settings.anthropic_default_haiku_model,
            "TERM": "xterm-256color",
            "DISABLE_AUTOUPDATER": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "PERSEVERANCE_SENTINEL": sentinel_path,
            "PERSEVERANCE_SESSION_DIR": workspace_dir,
        }
    )
    if settings.claude_code_disable_experimental_betas:
        env["CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS"] = "1"
    return env


def build_claude_argv(
    settings: Settings, *, session_id: str, workspace_dir: str, home_dir: str, prompt: str
) -> list[str]:
    return [
        settings.claude_bin,
        prompt,  # positional initial prompt -> INTERACTIVE session with a first message
        "--session-id", session_id,
        "--append-system-prompt-file", CONTRACT_PATH,
        # mcp.json lives under HOME (not the agent's workspace cwd) and carries the
        # MCP credentials directly to the server children.
        "--mcp-config", mcp_config_path(home_dir),
        "--strict-mcp-config",
        "--model", settings.anthropic_model,
        "--permission-mode", "acceptEdits",
        "--settings", settings_path(home_dir),
    ]
