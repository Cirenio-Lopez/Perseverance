"""Session lifecycle REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.models import SessionCreateRequest, SessionInfo
from app.git.runner import scrub_credentials
from app.sessions.manager import CapacityError

router = APIRouter()


@router.post("", response_model=SessionInfo, status_code=status.HTTP_201_CREATED)
async def create_session(request: Request, body: SessionCreateRequest) -> SessionInfo:
    if not body.repos:
        raise HTTPException(status_code=400, detail="at least one repository is required")
    if any(not r.clone_url for r in body.repos):
        raise HTTPException(status_code=400, detail="each repo requires a clone_url")
    manager = request.app.state.manager
    try:
        return await manager.create_session(body)
    except CapacityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        detail = scrub_credentials(f"failed to start session: {exc}")
        raise HTTPException(status_code=500, detail=detail) from exc


@router.get("", response_model=list[SessionInfo])
async def list_sessions(request: Request) -> list[SessionInfo]:
    return request.app.state.manager.list_info()


@router.get("/{sid}", response_model=SessionInfo)
async def get_session(request: Request, sid: str) -> SessionInfo:
    info = request.app.state.manager.get_info(sid)
    if info is None:
        raise HTTPException(status_code=404, detail="session not found")
    return info


@router.post("/{sid}/stop", response_model=SessionInfo)
async def stop_session(request: Request, sid: str) -> SessionInfo:
    manager = request.app.state.manager
    if manager.get_info(sid) is None:
        raise HTTPException(status_code=404, detail="session not found")
    await manager.stop_session(sid)
    return manager.get_info(sid)


@router.delete("/{sid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(request: Request, sid: str) -> Response:
    await request.app.state.manager.delete_session(sid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
