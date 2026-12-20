from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.modules.telephony.contracts import (
    AsteriskCallEventRequest,
    AsteriskDialRequest,
    AsteriskHangupRequest,
    UnifiedDialRequest,
    UnifiedHangupRequest,
    VoximplantCallEventRequest,
    VoximplantDialRequest,
    VoximplantHangupRequest,
)
from app.modules.telephony.service import TelephonyService

router = APIRouter(prefix="/api", tags=["telephony"])


def _get_service(request: Request) -> TelephonyService:
    return request.app.state.container.telephony


@router.post("/telephony/connect")
async def connect_telephony(
    provider: str | None = None,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.connect(provider)


@router.get("/telephony/caller-ids")
async def get_caller_ids(
    provider: str | None = None,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.list_caller_ids(provider)


@router.get("/telephony/asterisk/endpoints")
async def get_asterisk_endpoints(
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.list_asterisk_endpoints()


@router.post("/telephony/voximplant/dial")
async def dial_via_voximplant(
    payload: VoximplantDialRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    campaign = service.get_campaign(payload.campaign_id)
    return await service.dial(payload, campaign)


@router.post("/telephony/voximplant/hangup")
async def hangup_via_voximplant(
    payload: VoximplantHangupRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.hangup(payload)


@router.post("/telephony/asterisk/dial")
async def dial_via_asterisk(
    payload: AsteriskDialRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    campaign = service.get_campaign(payload.campaign_id)
    return await service.dial_asterisk(payload, campaign)


@router.post("/telephony/asterisk/hangup")
async def hangup_via_asterisk(
    payload: AsteriskHangupRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.hangup_asterisk(payload)


@router.post("/telephony/dial")
async def dial_unified(
    payload: UnifiedDialRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    campaign = service.get_campaign(payload.campaign_id)
    return await service.dial_unified(payload, campaign)


@router.post("/telephony/hangup")
async def hangup_unified(
    payload: UnifiedHangupRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.hangup_unified(payload)


@router.post("/webhooks/voximplant/call-event")
async def voximplant_call_event_webhook(
    payload: VoximplantCallEventRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.handle_webhook_event(payload)


@router.post("/webhooks/asterisk/call-event")
async def asterisk_call_event_webhook(
    payload: AsteriskCallEventRequest,
    service: TelephonyService = Depends(_get_service),
) -> dict[str, Any]:
    return await service.handle_asterisk_webhook_event(payload)
