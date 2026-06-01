"""Control-plane MCP access for the REST layer.

Builds the per-server argv + forwarded credential env from settings and exposes
typed helpers the Jira/Bitbucket routers call. Returns the *raw parsed* tool
output (dict/list/str); the routers adapt that into DTOs (so the shape-specific
mapping lives in one obvious place per domain).
"""

from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.mcp.client import McpClient, default_environment
from app.core.telemetry import get_logger

log = get_logger("perseverance.mcp.pool")


class McpPool:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.client = McpClient()

    # ---- env builders (default_environment + forwarded creds) ----
    def _jira_env(self) -> dict[str, str]:
        return {**default_environment(), **self.s.forwarded_env(self.s.mcp_jira_env_prefix)}

    def _bitbucket_env(self) -> dict[str, str]:
        return {**default_environment(), **self.s.forwarded_env(self.s.mcp_bitbucket_env_prefix)}

    # ---- pings (for /readyz) ----
    async def ping_jira(self) -> tuple[bool, str]:
        try:
            tools = await self.client.list_tools(
                self.s.jira_argv, self._jira_env(), startup_timeout=self.s.mcp_startup_timeout_s
            )
            return True, f"{len(tools)} tools"
        except Exception as exc:  # noqa: BLE001
            return False, f"{type(exc).__name__}: {exc}"

    async def ping_bitbucket(self) -> tuple[bool, str]:
        try:
            tools = await self.client.list_tools(
                self.s.bitbucket_argv,
                self._bitbucket_env(),
                startup_timeout=self.s.mcp_startup_timeout_s,
            )
            return True, f"{len(tools)} tools"
        except Exception as exc:  # noqa: BLE001
            return False, f"{type(exc).__name__}: {exc}"

    # ---- Jira ----
    async def jira_search(self, jql: str, limit: int) -> Any:
        return await self._jira_call(
            self.s.mcp_jira_tool_search,
            {"jql": jql, "limit": limit, "maxResults": limit},
        )

    async def jira_get_issue(self, issue_key: str) -> Any:
        return await self._jira_call(
            self.s.mcp_jira_tool_get_issue,
            {"issue_key": issue_key, "issueIdOrKey": issue_key, "key": issue_key},
        )

    async def jira_add_comment(self, issue_key: str, body: str) -> Any:
        return await self._jira_call(
            self.s.mcp_jira_tool_add_comment,
            {"issue_key": issue_key, "issueIdOrKey": issue_key, "body": body, "comment": body},
        )

    async def jira_transition(self, issue_key: str, transition: str) -> Any:
        return await self._jira_call(
            self.s.mcp_jira_tool_transition,
            {"issue_key": issue_key, "issueIdOrKey": issue_key,
             "transition": transition, "status": transition},
        )

    async def _jira_call(self, tool: str, arguments: dict[str, Any]) -> Any:
        return await self.client.call_tool(
            self.s.jira_argv,
            self._jira_env(),
            tool,
            arguments,
            startup_timeout=self.s.mcp_startup_timeout_s,
            tool_timeout=self.s.mcp_tool_timeout_s,
        )

    # ---- Bitbucket ----
    async def bitbucket_list_repos(self, query: str | None) -> Any:
        args: dict[str, Any] = {}
        if self.s.bitbucket_workspace:
            args["workspace"] = self.s.bitbucket_workspace
        if query:
            args["query"] = query
        return await self._bitbucket_call(self.s.mcp_bitbucket_tool_list_repos, args)

    async def bitbucket_list_branches(self, repo_slug: str) -> Any:
        args: dict[str, Any] = {"repo_slug": repo_slug, "repository": repo_slug}
        if self.s.bitbucket_workspace:
            args["workspace"] = self.s.bitbucket_workspace
        return await self._bitbucket_call(self.s.mcp_bitbucket_tool_list_branches, args)

    async def bitbucket_create_pull_request(
        self,
        repo_slug: str,
        title: str,
        description: str,
        source_branch: str,
        destination_branch: str,
    ) -> Any:
        args: dict[str, Any] = {
            "repo_slug": repo_slug,
            "repository": repo_slug,
            "title": title,
            "description": description,
            # cover both common naming styles for the branch fields
            "source_branch": source_branch,
            "sourceBranch": source_branch,
            "destination_branch": destination_branch,
            "destinationBranch": destination_branch,
            "target_branch": destination_branch,
        }
        if self.s.bitbucket_workspace:
            args["workspace"] = self.s.bitbucket_workspace
        return await self._bitbucket_call(self.s.mcp_bitbucket_tool_create_pr, args)

    async def _bitbucket_call(self, tool: str, arguments: dict[str, Any]) -> Any:
        return await self.client.call_tool(
            self.s.bitbucket_argv,
            self._bitbucket_env(),
            tool,
            arguments,
            startup_timeout=self.s.mcp_startup_timeout_s,
            tool_timeout=self.s.mcp_tool_timeout_s,
        )
