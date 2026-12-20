from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.modules.messaging.contracts import (
    FollowupMessageRecord,
    MessengerAccountProfilePublic,
    MessengerAccountProfileUpsert,
    SendFollowupRequest,
)
from app.modules.messaging.service import MessagingService

router = APIRouter(prefix="/api/messaging", tags=["messaging"])


def _get_service(request: Request) -> MessagingService:
    return request.app.state.container.messaging


@router.get("/status")
async def messaging_status(
    service: MessagingService = Depends(_get_service),
) -> dict[str, Any]:
    return service.get_status()


@router.get("/profiles", response_model=list[MessengerAccountProfilePublic])
async def list_messaging_profiles(
    service: MessagingService = Depends(_get_service),
) -> list[MessengerAccountProfilePublic]:
    return service.list_profiles()


@router.post("/profiles", response_model=MessengerAccountProfilePublic)
async def create_messaging_profile(
    payload: MessengerAccountProfileUpsert,
    service: MessagingService = Depends(_get_service),
) -> MessengerAccountProfilePublic:
    return service.upsert_profile(payload)


@router.put("/profiles/{profile_id}", response_model=MessengerAccountProfilePublic)
async def update_messaging_profile(
    profile_id: str,
    payload: MessengerAccountProfileUpsert,
    service: MessagingService = Depends(_get_service),
) -> MessengerAccountProfilePublic:
    return service.upsert_profile(payload, profile_id=profile_id)


@router.delete("/profiles/{profile_id}")
async def remove_messaging_profile(
    profile_id: str,
    service: MessagingService = Depends(_get_service),
) -> dict[str, Any]:
    deleted = service.delete_profile(profile_id)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail=f"Профиль мессенджеров '{profile_id}' не найден",
        )
    return {"ok": True, "deleted_profile_id": profile_id}


@router.get("/messages", response_model=list[FollowupMessageRecord])
async def list_followup_messages(
    campaign_id: str | None = None,
    attempt_id: str | None = None,
    service: MessagingService = Depends(_get_service),
) -> list[FollowupMessageRecord]:
    return service.list_messages(campaign_id=campaign_id, attempt_id=attempt_id)


@router.post("/send", response_model=FollowupMessageRecord)
async def manual_send_followup(
    payload: SendFollowupRequest,
    service: MessagingService = Depends(_get_service),
) -> FollowupMessageRecord:
    try:
        return await service.send_followup(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/retry/{message_id}", response_model=FollowupMessageRecord)
async def retry_followup(
    message_id: str,
    service: MessagingService = Depends(_get_service),
) -> FollowupMessageRecord:
    try:
        return await service.retry_message(message_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
