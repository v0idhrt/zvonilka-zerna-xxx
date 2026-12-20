from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, File, Form, Request, UploadFile

from app.modules.campaigns.contracts import CampaignConfig, SyncAgentResponse
from app.modules.campaigns.service import CampaignsService

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])


def _get_service(request: Request) -> CampaignsService:
    return request.app.state.container.campaigns


@router.get("", response_model=list[CampaignConfig])
async def list_campaigns(service: CampaignsService = Depends(_get_service)) -> list[CampaignConfig]:
    return service.list_campaigns()


@router.post("", response_model=CampaignConfig)
async def create_campaign(
    payload: CampaignConfig,
    service: CampaignsService = Depends(_get_service),
) -> CampaignConfig:
    return service.create_campaign(payload)


@router.get("/{campaign_id}", response_model=CampaignConfig)
async def get_campaign(
    campaign_id: str,
    service: CampaignsService = Depends(_get_service),
) -> CampaignConfig:
    return service.get_campaign(campaign_id)


@router.put("/{campaign_id}", response_model=CampaignConfig)
async def update_campaign(
    campaign_id: str,
    payload: CampaignConfig,
    service: CampaignsService = Depends(_get_service),
) -> CampaignConfig:
    return service.update_campaign(campaign_id, payload)


@router.patch("/{campaign_id}")
async def patch_campaign(
    campaign_id: str,
    payload: dict[str, Any] = Body(default_factory=dict),
    service: CampaignsService = Depends(_get_service),
) -> dict[str, Any]:
    return service.patch_campaign(campaign_id, payload)


@router.delete("/{campaign_id}")
async def delete_campaign(
    campaign_id: str,
    service: CampaignsService = Depends(_get_service),
) -> dict[str, Any]:
    return service.delete_campaign(campaign_id)


@router.post("/{campaign_id}/kb/upload", response_model=CampaignConfig)
async def upload_kb_document(
    campaign_id: str,
    file: UploadFile = File(...),
    title: str | None = Form(None),
    service: CampaignsService = Depends(_get_service),
) -> CampaignConfig:
    return await service.upload_kb_document(campaign_id, file, title)


@router.post("/{campaign_id}/sync-agent", response_model=SyncAgentResponse)
async def sync_campaign_to_elevenlabs(
    campaign_id: str,
    service: CampaignsService = Depends(_get_service),
) -> SyncAgentResponse:
    return await service.sync_agent(campaign_id)
