from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.modules.workspace.contracts import WorkspaceSnapshot, WorkspaceUpdate
from app.modules.workspace.service import WorkspaceService

router = APIRouter(prefix="/api", tags=["frontend-bridge"])


def _get_service(request: Request) -> WorkspaceService:
    return request.app.state.container.workspace


@router.get("/workspace")
async def get_workspace(
    service: WorkspaceService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.read_workspace()


@router.post("/workspace/hydrate")
async def hydrate_workspace(
    payload: WorkspaceSnapshot,
    service: WorkspaceService = Depends(_get_service),
) -> dict[str, Any]:
    try:
        return await service.read_workspace(payload.db)
    except (AttributeError, KeyError, TypeError, ValueError):
        raise HTTPException(422, "Некорректная структура рабочей области") from None


@router.put("/workspace")
async def put_workspace(
    payload: WorkspaceUpdate,
    service: WorkspaceService = Depends(_get_service),
) -> dict[str, Any]:
    try:
        return await service.write_workspace(payload.db, payload.sync_elevenlabs)
    except (AttributeError, KeyError, TypeError, ValueError):
        raise HTTPException(422, "Некорректная структура рабочей области") from None
