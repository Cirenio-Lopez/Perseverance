# infra

Deployment notes + IaC stubs for running Perseverance on AWS.

## MVP topology: one Fargate task, two containers

```
                    ALB (sticky sessions on, raised idle timeout)
                              │
                  ┌───────────┴────────────┐  one Fargate task
                  │  backend+claude  :8000  │
                  │     ──localhost:4000──►  │
                  │  litellm sidecar :4000  │
                  └─────────────────────────┘
                              │ egress (restricted)
              enterprise Claude endpoint · Bitbucket · Jira
```

- The two containers share the task's network namespace, so the backend reaches
  the proxy at `http://localhost:4000` (same value works in docker-compose via the
  `litellm` service name; the backend re-applies it per session).
- `linuxParameters.initProcessEnabled = true` on the backend container reaps the
  git/build grandchildren `claude` spawns (the compose equivalent is `init: true`).
- `/workspace` uses **ephemeral task storage**; size it for N concurrent shallow
  clones + per-session HOMEs. A task restart drops all in-flight sessions
  (acceptable for the MVP — documented).
- All secrets come from **Secrets Manager** via the task definition `secrets`
  block; nothing is baked into the image or `settings.json`.
- **WebSockets are process-bound.** A session's PTY lives only in the task that
  owns it, so enable **ALB sticky sessions** (session affinity) and raise the ALB
  idle timeout for long autonomous runs. Never try to fan PTY output over Redis
  pub/sub — it cannot move a file descriptor between tasks.
- Restrict VPC egress to the enterprise Claude upstream + Bitbucket + Jira to
  limit exfiltration if a prompt-injection succeeds.

See [`fargate-task-def.example.json`](fargate-task-def.example.json) for a starting task definition.

## The four prod seams (designed in, not built for the MVP)

1. **Split LiteLLM** into its own internal ECS service (today it's a sidecar).
2. **Task-per-session isolation** — move the PTY/agent runner to a Fargate
   `RunTask` per session (or Firecracker microVM) for true multi-tenant isolation.
   The session manager already encapsulates spawn/teardown behind one class.
3. **Shared MCP server pool service** — the control-plane MCP access
   (`app/mcp/pool.py`) is already separate from each session's `--mcp-config`
   servers and can be promoted to its own service.
4. **Stateless control plane on DynamoDB** — session metadata already lives behind
   the `SessionStore` interface (`app/core/store.py`); swap the in-memory adapter
   for DynamoDB and route terminals by session affinity.

## Build & push the images

```bash
# backend + claude (multi-stage: builds the frontend, bundles it as static)
docker build -t <registry>/perseverance-backend:<tag> \
  --build-arg BASE_IMAGE=<your-base> --build-arg CLAUDE_CODE_VERSION=<pinned> .

# litellm proxy
docker build -t <registry>/perseverance-litellm:<tag> \
  --build-arg LITELLM_VERSION=<pinned-good-version> ./litellm-proxy
```
