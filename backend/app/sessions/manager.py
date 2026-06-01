"""Session registry + lifecycle orchestration.

Owns the dict of live Sessions, enforces the concurrency cap, runs the
provisioning pipeline (resolve -> clone -> write config -> proxy check -> spawn),
and runs a per-session monitor that performs backend-owned delivery and
finalizes status. Metadata snapshots are mirrored into the store so GET endpoints
survive reaping (prod seam: swap the store for DynamoDB).
"""

from __future__ import annotations

import asyncio
import os
import shutil
import time
import uuid

from app.agent import config_writer
from app.agent import prompt as prompt_mod
from app.api.jira import adapt_issue
from app.core.config import Settings
from app.core.models import (
    TERMINAL_STATUSES,
    RepoState,
    SessionCreateRequest,
    SessionInfo,
    SessionStatus,
)
from app.core.proxy import check_model
from app.core.store import SessionStore
from app.core.telemetry import get_logger
from app.git.clone import clone_repo, resolve_branch
from app.git.runner import scrub_credentials
from app.mcp.pool import McpPool
from app.sessions import delivery as delivery_mod
from app.sessions import pty
from app.sessions.session import Session
from app.sessions.spawn_env import build_claude_argv, build_session_env

log = get_logger("perseverance.manager")


class CapacityError(Exception):
    pass


class SessionManager:
    def __init__(self, *, settings: Settings, store: SessionStore, pool: McpPool) -> None:
        self.settings = settings
        self.store = store
        self.pool = pool
        self.sessions: dict[str, Session] = {}
        self._lock = asyncio.Lock()

    # ---- queries ----
    @property
    def active_count(self) -> int:
        return sum(1 for s in self.sessions.values() if s.status not in TERMINAL_STATUSES)

    def get(self, sid: str) -> Session | None:
        return self.sessions.get(sid)

    def list_info(self) -> list[SessionInfo]:
        return self.store.list()

    def get_info(self, sid: str) -> SessionInfo | None:
        session = self.sessions.get(sid)
        if session:
            return session.to_info()
        return self.store.get(sid)

    # ---- state helpers ----
    def _persist(self, session: Session) -> None:
        self.store.put(session.to_info())

    def _set_status(self, session: Session, status: SessionStatus, **kw) -> None:
        session.status = status
        for key, value in kw.items():
            setattr(session, key, value)
        self._persist(session)

    # ---- creation ----
    async def create_session(self, request: SessionCreateRequest) -> SessionInfo:
        async with self._lock:
            if self.active_count >= self.settings.max_sessions:
                raise CapacityError(
                    f"capacity reached ({self.settings.max_sessions} active sessions)"
                )
            sid = str(uuid.uuid4())
            workspace = os.path.join(self.settings.workspace_root, sid)
            home = os.path.join(workspace, "home")
            sentinel = os.path.join(workspace, ".perseverance", "stop.sentinel")
            manifest = os.path.join(workspace, ".perseverance", "delivery.json")
            os.makedirs(home, exist_ok=True)

            session = Session(
                session_id=sid,
                issue_key=request.issue_key,
                workspace_dir=workspace,
                home_dir=home,
                sentinel_path=sentinel,
                manifest_path=manifest,
                ring_cap=self.settings.ring_buffer_bytes,
            )
            session.repos = [
                RepoState(repo_slug=r.repo_slug, requested_branch=r.branch) for r in request.repos
            ]
            self.sessions[sid] = session
            self._set_status(session, SessionStatus.CREATING)

        try:
            await self._provision(session, request)
        except Exception as exc:  # noqa: BLE001
            log.exception("provisioning failed", extra={"sid": session.id})
            self._set_status(session, SessionStatus.FAILED, error=scrub_credentials(str(exc)))
            await self._cleanup_workspace(session)
            raise

        return session.to_info()

    async def _provision(self, session: Session, request: SessionCreateRequest) -> None:
        s = self.settings

        # Load the Jira issue for the prompt (best-effort).
        issue = None
        try:
            raw = await self.pool.jira_get_issue(request.issue_key)
            issue = adapt_issue(raw)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not load issue", extra={"key": request.issue_key, "error": str(exc)})

        # Resolve branches (develop -> master -> default).
        self._set_status(session, SessionStatus.RESOLVING)
        build_commands: dict[str, str | None] = {}
        for r in request.repos:
            branch = await resolve_branch(s, r.clone_url, r.branch)
            for rs in session.repos:
                if rs.repo_slug == r.repo_slug:
                    rs.resolved_branch = branch
                    break
            build_commands[r.repo_slug] = r.build_command
        self._persist(session)

        # Clone.
        self._set_status(session, SessionStatus.CLONING)
        for r in request.repos:
            branch = next(rs.resolved_branch for rs in session.repos if rs.repo_slug == r.repo_slug)
            dest = os.path.join(session.workspace_dir, r.repo_slug)
            await clone_repo(s, r.clone_url, dest, branch or "")

        # Per-session Claude config.
        config_writer.write_session_config(
            settings=s, workspace_dir=session.workspace_dir, home_dir=session.home_dir
        )

        # Fail fast if the proxy/model tiers are misconfigured (no PTY otherwise).
        self._set_status(session, SessionStatus.PROXY_CHECK)
        for model in (s.anthropic_model, s.anthropic_default_haiku_model):
            ok, detail = await check_model(s, model)
            if not ok:
                raise RuntimeError(f"LiteLLM proxy check failed for '{model}': {detail}")

        # Spawn the interactive claude PTY.
        self._set_status(session, SessionStatus.SPAWNING)
        prompt_text = prompt_mod.build_initial_prompt(
            issue, request, session.repos, build_commands
        )
        env = build_session_env(
            s,
            home_dir=session.home_dir,
            workspace_dir=session.workspace_dir,
            sentinel_path=session.sentinel_path,
        )
        argv = build_claude_argv(
            s,
            session_id=session.id,
            workspace_dir=session.workspace_dir,
            home_dir=session.home_dir,
            prompt=prompt_text,
        )

        cloned = ", ".join(
            f"{rs.repo_slug}@{rs.resolved_branch or '?'}" for rs in session.repos
        )
        session.feed_text(
            f"\x1b[36m[perseverance] session {session.id}\r\n"
            f"  cloned: {cloned}\r\n  launching claude...\x1b[0m\r\n\r\n"
        )
        await pty.spawn(
            session, argv, env, session.workspace_dir, rows=session.rows, cols=session.cols
        )
        self._set_status(session, SessionStatus.RUNNING)
        session.monitor_task = asyncio.create_task(self._monitor(session))

    # ---- monitor: delivery + finalize ----
    async def _monitor(self, session: Session) -> None:
        proc = session.proc
        assert proc is not None
        cancelled = False
        try:
            while proc.returncode is None:
                await self._maybe_deliver(session)
                try:
                    await asyncio.wait_for(asyncio.shield(proc.wait()), timeout=2.0)
                except asyncio.TimeoutError:
                    pass
        except asyncio.CancelledError:
            cancelled = True
            raise
        except Exception:  # noqa: BLE001
            log.exception("monitor loop error", extra={"sid": session.id})
        finally:
            # On cancellation (delete_session) do NOT deliver or finalize — the
            # session is being torn down and the workspace may be about to vanish.
            if not cancelled:
                await self._maybe_deliver(session)  # catch a manifest written right at the end
                session.exit_code = proc.returncode
                if session.status not in TERMINAL_STATUSES:
                    done = (
                        SessionStatus.COMPLETED
                        if proc.returncode in (0, None)
                        else SessionStatus.FAILED
                    )
                    self._set_status(session, done)
                session.feed_text(
                    f"\r\n\x1b[36m[perseverance] session ended (exit {proc.returncode})\x1b[0m\r\n"
                )

    async def _maybe_deliver(self, session: Session) -> None:
        # Never deliver for a session that is being stopped/terminated/deleted.
        if (
            session.stopping
            or session.status == SessionStatus.TERMINATED
            or session.delivery_done
            or not os.path.exists(session.manifest_path)
        ):
            return
        session.delivery_done = True
        session.feed_text(
            "\r\n\x1b[33m[perseverance] delivery manifest detected — pushing, "
            "opening PR(s), updating Jira...\x1b[0m\r\n"
        )
        try:
            result = await delivery_mod.run_delivery(self.settings, self.pool, session)
            urls = result.get("pr_urls", [])
            session.pr_url = urls[0] if urls else None
            self._persist(session)
            if urls:
                body = "".join(f"  {u}\r\n" for u in urls)
                session.feed_text(f"\x1b[32m[perseverance] PR(s):\r\n{body}\x1b[0m")
            else:
                session.feed_text(
                    "\x1b[32m[perseverance] delivery complete (no PR URL returned)\x1b[0m\r\n"
                )
        except Exception as exc:  # noqa: BLE001
            log.exception("delivery failed", extra={"sid": session.id})
            session.feed_text(f"\r\n\x1b[31m[perseverance] delivery failed: {exc}\x1b[0m\r\n")
            # Never overwrite a terminal status (e.g. a concurrent TERMINATED).
            if session.status not in TERMINAL_STATUSES:
                self._set_status(session, SessionStatus.FAILED, error=f"delivery failed: {exc}")

    # ---- teardown ----
    async def stop_session(self, sid: str) -> None:
        session = self.sessions.get(sid)
        if not session:
            return
        session.stopping = True  # gate delivery off before we kill the process
        await pty.terminate(session)
        if session.status not in TERMINAL_STATUSES:
            self._set_status(session, SessionStatus.TERMINATED)

    async def delete_session(self, sid: str) -> None:
        await self.stop_session(sid)
        session = self.sessions.pop(sid, None)
        if session:
            # Cancel AND await the monitor before deleting files, so its finally
            # never races shutil.rmtree (and never runs delivery — `stopping` is set).
            if session.monitor_task:
                session.monitor_task.cancel()
                try:
                    await session.monitor_task
                except asyncio.CancelledError:
                    pass
                except Exception:  # noqa: BLE001
                    log.exception("monitor cleanup error", extra={"sid": sid})
            await self._cleanup_workspace(session)
        self.store.delete(sid)

    async def _cleanup_workspace(self, session: Session) -> None:
        shutil.rmtree(session.workspace_dir, ignore_errors=True)

    async def reap_idle(self) -> None:
        now = time.time()
        for sid, session in list(self.sessions.items()):
            if session.status in TERMINAL_STATUSES:
                # Sweep workspaces of long-finished sessions to free disk.
                if now - session.last_active > self.settings.session_idle_timeout_s:
                    await self._cleanup_workspace(session)
                    self.sessions.pop(sid, None)
                continue
            idle = now - session.last_active
            runtime = now - session.created_at
            if idle > self.settings.session_idle_timeout_s or runtime > self.settings.session_max_runtime_s:
                log.info("reaping session", extra={"sid": sid, "idle": idle, "runtime": runtime})
                await self.stop_session(sid)

    async def shutdown(self) -> None:
        for sid in list(self.sessions.keys()):
            await self.stop_session(sid)
