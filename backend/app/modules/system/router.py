from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.modules.system.contracts import CredentialsUpdateRequest, HealthResponse
from app.modules.system.service import SystemService

router = APIRouter(prefix="/api", tags=["system"])


def _get_service(request: Request) -> SystemService:
    return request.app.state.container.system


@router.get("/health", response_model=HealthResponse)
async def get_health(service: SystemService = Depends(_get_service)) -> HealthResponse:
    return service.get_health()


@router.post("/settings/credentials", response_model=HealthResponse)
async def update_credentials(
    payload: CredentialsUpdateRequest,
    service: SystemService = Depends(_get_service),
) -> HealthResponse:
    return service.apply_credentials_update(payload)


@router.get("/system/credentials")
async def read_system_credentials(
    service: SystemService = Depends(_get_service),
) -> dict[str, Any]:
    return service.get_public_credentials()


@router.put("/system/credentials")
async def put_system_credentials(
    payload: CredentialsUpdateRequest,
    service: SystemService = Depends(_get_service),
) -> dict[str, Any]:
    return service.put_system_credentials(payload)
