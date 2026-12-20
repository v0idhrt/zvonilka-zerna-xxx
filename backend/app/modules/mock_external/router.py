from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse

from app.modules.mock_external.contracts import ElevatorReserveRequest
from app.modules.mock_external.service import MockExternalService

router = APIRouter(prefix="/mock-external", tags=["mock-external"])


def _get_service(request: Request) -> MockExternalService:
    return request.app.state.container.mock_external


@router.get("/quotations")
async def get_market_quotations(
    crop: str = Query(..., description="Название культуры"),
    simulate_slow_ms: int = Query(0, ge=0, le=15000),
    service: MockExternalService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.get_quotations(crop, simulate_slow_ms=simulate_slow_ms)


@router.post("/elevator-slots/reserve")
async def reserve_elevator_slot(
    payload: ElevatorReserveRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    service: MockExternalService = Depends(_get_service),
) -> JSONResponse:
    if payload.simulate_slow_ms > 0:
        await asyncio.sleep(payload.simulate_slow_ms / 1000.0)

    status_code, body = service.reserve_slot(payload, idempotency_key=idempotency_key)
    return JSONResponse(status_code=status_code, content=body)
