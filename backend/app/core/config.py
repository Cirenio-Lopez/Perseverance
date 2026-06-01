"""Application configuration (pydantic-settings).

All values come from environment variables (see `.env.example`). Field names map
to UPPER_SNAKE env vars case-insensitively, e.g. `anthropic_base_url` <- ANTHROPIC_BASE_URL.

Proprietary touch-points (MCP launch command/args, tool names, credential env
prefixes) are all configurable so the real servers drop in without code changes.
"""

from __future__ import annotations

import os
import shlex

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- app / limits ----
    workspace_root: str = "/workspace"
    max_sessions: int = 5
    session_idle_timeout_s: int = 3600
    session_max_runtime_s: int = 14400
    ring_buffer_bytes: int = 524_288
    cors_allow_origins: str = "http://localhost:5173"
    log_level: str = "INFO"
    perseverance_static_dir: str | None = None

    claude_bin: str = "claude"
    git_bin: str = "git"

    # ---- Claude Code -> LiteLLM proxy ----
    anthropic_base_url: str = "http://litellm:4000"
    # Bearer token Claude Code sends to LiteLLM. Defaults to the master key.
    anthropic_auth_token: str = ""
    litellm_master_key: str = ""
    anthropic_model: str = "claude-main"
    anthropic_default_haiku_model: str = "claude-haiku"
    # Set true only if the enterprise model is Bedrock/Vertex-backed (not native Anthropic).
    claude_code_disable_experimental_betas: bool = False

    # ---- MCP launch contract ----
    mcp_jira_command: str = "python"
    mcp_jira_args: str = "-m jira_mcp"
    mcp_bitbucket_command: str = "python"
    mcp_bitbucket_args: str = "-m bitbucket_mcp"
    mcp_jira_env_prefix: str = "JIRA_"
    mcp_bitbucket_env_prefix: str = "BITBUCKET_"
    mcp_startup_timeout_s: float = 30.0
    mcp_tool_timeout_s: float = 60.0

    # ---- MCP tool names (adapt to your servers) ----
    mcp_jira_tool_search: str = "search_issues"
    mcp_jira_tool_get_issue: str = "get_issue"
    mcp_jira_tool_add_comment: str = "add_comment"
    mcp_jira_tool_transition: str = "transition_issue"
    mcp_bitbucket_tool_list_repos: str = "list_repositories"
    mcp_bitbucket_tool_list_branches: str = "list_branches"
    mcp_bitbucket_tool_create_pr: str = "create_pull_request"

    # ---- Jira / Bitbucket (passed through to MCP children; names per your servers) ----
    jira_project_key: str = ""
    bitbucket_workspace: str = ""

    # ---- git (backend-owned clone/push; token never reaches Claude) ----
    git_http_username: str = "x-token-auth"
    git_http_token: str = ""
    bitbucket_token: str = ""
    git_author_name: str = "Perseverance Bot"
    git_author_email: str = "perseverance-bot@example.com"

    # ---------- derived helpers ----------
    @property
    def auth_token(self) -> str:
        return self.anthropic_auth_token or self.litellm_master_key

    @property
    def git_token(self) -> str:
        return self.git_http_token or self.bitbucket_token

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def jira_argv(self) -> list[str]:
        return [self.mcp_jira_command, *shlex.split(self.mcp_jira_args)]

    @property
    def bitbucket_argv(self) -> list[str]:
        return [self.mcp_bitbucket_command, *shlex.split(self.mcp_bitbucket_args)]

    def forwarded_env(self, prefix: str) -> dict[str, str]:
        """All process env vars starting with `prefix` (e.g. JIRA_/BITBUCKET_).

        These are forwarded to the corresponding MCP server process so whatever
        credential variable names your servers expect are passed through without
        the backend needing to know them.
        """
        return {k: v for k, v in os.environ.items() if k.startswith(prefix)}


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
