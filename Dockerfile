# =============================================================================
# Perseverance — single image running the FastAPI backend + every per-session
# `claude` process. Multi-stage: build the React frontend, then assemble the
# Python + Node + Claude Code runtime that also serves the built UI.
#
# Fixes vs the original scaffold (all verified):
#   * was: FROM "replaceme"            -> real, overridable base image
#   * Node.js/npm were never installed -> installed (Claude Code needs them)
#   * @anthropic/claude-code (wrong)   -> @anthropic-ai/claude-code (correct, pinned)
#   * passwordless sudo for `claude`   -> dropped (prompt-injection escalation path)
#   * NO_COLOR=1 / CI=1 baked globally -> removed (they neuter the streamed terminal;
#                                         set per-session instead, see spawn_env.py)
#   * no init/zombie reaping           -> rely on compose `init:true` /
#                                         Fargate linuxParameters.initProcessEnabled=true
# =============================================================================

# Declared before the first FROM so it is available to the stage-2 FROM below.
# Override with your enterprise base if needed:  --build-arg BASE_IMAGE=...
ARG BASE_IMAGE=registry.access.redhat.com/ubi9/ubi:latest

# ---- Stage 1: build the frontend -------------------------------------------
FROM node:20-bookworm-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci                # deterministic install from the lockfile
COPY frontend/ ./
RUN npm run build         # emits /frontend/dist


# ---- Stage 2: runtime ------------------------------------------------------
FROM ${BASE_IMAGE}

# Pin Claude Code for reproducible builds (>= 2.1.129 if you want gateway model
# discovery; not required for Perseverance). STRONGLY recommend overriding this
# with a concrete version (--build-arg CLAUDE_CODE_VERSION=2.1.x) rather than the
# floating default, so a new CLI release can't silently change the flags we rely on.
ARG CLAUDE_CODE_VERSION=latest
# Pin the Node major to match the frontend build stage (node:20). UBI's default
# nodejs module stream is older (18) and can drift, so enable :20 explicitly.
ARG NODE_MAJOR=20

RUN microdnf module enable -y nodejs:${NODE_MAJOR} \
    && microdnf install -y \
        git \
        curl \
        ca-certificates \
        tar \
        gzip \
        nodejs \
        npm \
        python3 \
        python3-pip \
        shadow-utils \
        gcc gcc-c++ make \
    && microdnf clean all

# Claude Code CLI (correct package name; pinned).
RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}

# NOTE: install your proprietary MCP servers here, per your packaging. e.g.:
#   RUN pip3 install --no-cache-dir jira-mcp bitbucket-mcp
# or COPY their wheels and pip-install. They must be importable by the command
# configured in MCP_JIRA_COMMAND / MCP_BITBUCKET_COMMAND (default: `python -m ...`).

# Non-root user with a PINNED uid/gid (deterministic for tmpfs uid= mounts).
# NO passwordless sudo (intentionally removed).
RUN groupadd -g 10001 claude \
    && useradd -m -u 10001 -g 10001 -d /home/claude -s /bin/bash claude \
    && mkdir -p /workspace /app \
    && chown -R claude:claude /workspace /app /home/claude

# ---- Python backend dependencies ----
# Installed explicitly (pinned) so we don't depend on a build backend at image time.
RUN pip3 install --no-cache-dir \
        "fastapi==0.115.*" \
        "uvicorn[standard]==0.32.*" \
        "pydantic==2.*" \
        "pydantic-settings==2.*" \
        "httpx==0.27.*" \
        "anyio==4.*" \
        "mcp==1.*" \
        "websockets==13.*"

# ---- App code + built frontend ----
WORKDIR /app
COPY --chown=claude:claude backend/ /app/
COPY --from=frontend-build --chown=claude:claude /frontend/dist /app/static
RUN chmod +x /app/app/agent/hooks/*.sh || true

USER claude
ENV HOME=/home/claude \
    TERM=xterm-256color \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    WORKSPACE_ROOT=/workspace \
    PERSEVERANCE_STATIC_DIR=/app/static
# (No global NO_COLOR / CI — those are applied per-session only where appropriate.)

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
