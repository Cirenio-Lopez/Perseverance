# Perseverance

A containerized web app that uses the **Claude Code CLI** to autonomously
complete Jira stories by changing Bitbucket repositories. You pick a story,
point at the relevant repos/branches, add context, and watch Claude Code
**plan → (you approve in the terminal) → implement → build/test → open a PR →
update Jira** — live, in a streamed terminal you can also type into.

> Design rationale, verified decisions, and the full architecture live in the
> approved plan: `~/.claude/plans/humming-sniffing-feather.md`.

## How it works

```
React (Vite)  ──HTTP/WS──►  FastAPI backend ──► [per session] git clone +
                                  │                            `claude` in a PTY
   control plane (no Claude):     │                            (streamed over WS)
   MCP client ──► jira-mcp        │
              └─► bitbucket-mcp   └──► ANTHROPIC_BASE_URL=http://litellm:4000
                                            │
                                  LiteLLM proxy ──► enterprise Claude endpoint
```

- **Single container** runs the backend + every per-session `claude` process.
  Each session gets an isolated `/workspace/<id>` and its **own `HOME`** (this
  prevents documented `~/.claude.json` corruption under concurrency).
- The backend acts as an **MCP client** to the proprietary `jira-mcp` /
  `bitbucket-mcp` servers to populate the UI (stories/repos/branches), and the
  per-session `claude` gets those same servers via `--mcp-config --strict-mcp-config`.
- The plan→approve gate is **terminal-only**: Claude posts the plan to Jira,
  prints it, and stops; you type into the streamed terminal to continue.
- The **backend** owns `git clone` and the final `git push` with token-free
  remotes, and refuses to push to protected branches. The Jira/Bitbucket
  credentials are **not** placed in the `claude` process environment — they are
  written only into the per-session `mcp.json` (under HOME, chmod 600) so the MCP
  servers get them while the agent's Bash tool does not.

> **Security note (residual):** sessions share one container/user, so a
> determined prompt-injection with shell access could still read files/secrets
> the backend can reach (e.g. the `mcp.json`, or the LiteLLM key that `claude`
> needs in its env). Untrusted Jira/repo text is fenced as data in the prompt and
> the permission allow/deny list + a PreToolUse push-guard constrain the agent,
> but **true multi-tenant isolation is the task-per-session prod seam** (see
> `infra/README.md`). Run only against repos/stories you trust until then.

## What you must provide (enterprise machine)

The app is wired to consume these via env/config — nothing to re-code:

1. **MCP launch contract** — `MCP_JIRA_COMMAND/_ARGS`, `MCP_BITBUCKET_COMMAND/_ARGS`,
   the tool names (`MCP_*_TOOL_*`), and the credential env vars your servers read
   (forwarded by the `JIRA_` / `BITBUCKET_` prefixes). Install the servers in the
   `Dockerfile` (see the commented `pip3 install` line).
2. **Enterprise Claude endpoint** — fill the `<...>` in `litellm-proxy/config.yaml`.
3. **Base image** — `--build-arg BASE_IMAGE=...` (defaults to UBI 9).
4. **Secrets** — copy `.env.example` to `.env` and fill in.

The Jira/Bitbucket REST adapters in `backend/app/api/{jira,bitbucket}.py` parse
tool results defensively and are the documented place to tweak argument/field
mapping for your specific servers.

## Run locally

```bash
cp .env.example .env          # then fill it in
docker compose up --build     # backend on :8000, litellm on :4000 (internal)

# frontend (separate terminal, on the host):
cd frontend && npm install && npm run dev   # http://localhost:5173
```

> The backend's PTY layer uses Linux APIs (`os.openpty` + `add_reader`) that do
> **not** work on native Windows — always run the backend inside the container
> (compose), never via a host Python on Windows. The Vite frontend runs fine on
> any host.

Health: `GET http://localhost:8000/readyz` reports proxy + MCP reachability.

## Deploying to AWS (MVP)

One Fargate task, two containers (backend+claude, litellm sidecar) sharing the
task network (`localhost:4000`), behind an ALB with **sticky sessions** (PTYs
are process-bound). See [`infra/README.md`](infra/README.md) for the four
documented "prod seams" (split the proxy, task-per-session isolation, shared MCP
pool, stateless control plane on DynamoDB).
