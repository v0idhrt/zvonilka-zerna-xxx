from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.modules.dialer.contracts import DialerStartRequest, DialerTickRequest
from app.modules.dialer.service import DialerService

router = APIRouter(prefix="/api/dialer", tags=["dialer"])


def _get_service(request: Request) -> DialerService:
    return request.app.state.container.dialer


@router.get("/status")
async def get_dialer_status(service: DialerService = Depends(_get_service)) -> dict[str, Any]:
    return {"campaigns": service.get_all_status()}


@router.post("/{campaign_id}/start")
async def start_campaign_dialer(
    campaign_id: str,
    payload: DialerStartRequest | None = None,
    service: DialerService = Depends(_get_service),
) -> dict[str, Any]:
    campaign = service.get_campaign(campaign_id)
    service.set_campaign_enabled(
        campaign_id,
        enabled=True,
        concurrency=payload.concurrency if payload else None,
    )
    return service.get_campaign_status(campaign)


@router.post("/{campaign_id}/pause")
async def pause_campaign_dialer(
    campaign_id: str,
    service: DialerService = Depends(_get_service),
) -> dict[str, Any]:
    campaign = service.get_campaign(campaign_id)
    service.set_campaign_enabled(campaign_id, enabled=False)
    return service.get_campaign_status(campaign)


@router.post("/{campaign_id}/tick")
async def tick_campaign_dialer(
    campaign_id: str,
    payload: DialerTickRequest | None = None,
    service: DialerService = Depends(_get_service),
) -> dict[str, Any]:
    campaign = service.get_campaign(campaign_id)
    req = payload or DialerTickRequest()
    return await service.tick_campaign(
        campaign,
        max_calls=req.max_calls,
        force_ignore_window=req.force_ignore_window,
    )
