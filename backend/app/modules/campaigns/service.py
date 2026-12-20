from __future__ import annotations

from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from app.kernel.clock import utc_now_iso
from app.kernel.events import CampaignDeleted, EventBus
from app.modules.campaigns.contracts import (
    AgentSyncPort,
    CampaignConfig,
    DialerTogglePort,
    KBDocument,
    SyncAgentResponse,
)
from app.modules.campaigns.repo import CampaignRepository

_DELIVERY_PATCH_KEYS = (
    "caller_id",
    "timezone",
    "work_window_start",
    "work_window_end",
    "max_retries",
    "retry_interval_minutes",
    "silence_hangup_seconds",
    "post_call_webhook_url",
    "messaging_profile_id",
)


class CampaignsService:
    """Use-cases for campaign CRUD, KB upload, agent sync, and dialer toggling."""

    def __init__(
        self,
        repo: CampaignRepository,
        events: EventBus,
        agent_sync: AgentSyncPort | None = None,
        dialer_toggle: DialerTogglePort | None = None,
    ) -> None:
        self._repo = repo
        self._events = events
        self._agent_sync = agent_sync
        self._dialer_toggle = dialer_toggle

    def bind_agent_sync(self, port: AgentSyncPort) -> None:
        self._agent_sync = port

    def bind_dialer_toggle(self, port: DialerTogglePort) -> None:
        self._dialer_toggle = port

    def _require_campaign(self, campaign_id: str) -> CampaignConfig:
        campaign = self._repo.get(campaign_id)
        if campaign is None:
            raise HTTPException(status_code=404, detail=f"Кампания '{campaign_id}' не найдена")
        return campaign

    def list_campaigns(self) -> list[CampaignConfig]:
        return self._repo.list_all()

    def create_campaign(self, payload: CampaignConfig) -> CampaignConfig:
        return self._repo.save(payload)

    def get_campaign(self, campaign_id: str) -> CampaignConfig:
        return self._require_campaign(campaign_id)

    def update_campaign(self, campaign_id: str, payload: CampaignConfig) -> CampaignConfig:
        existing = self._repo.get(campaign_id)
        updated = payload.model_copy(update={"id": campaign_id})
        if existing and updated.elevenlabs_agent_id is None and existing.elevenlabs_agent_id:
            updated.elevenlabs_agent_id = existing.elevenlabs_agent_id
        return self._repo.save(updated)

    def _apply_delivery_patch(
        self,
        data: dict[str, Any],
        payload: dict[str, Any],
    ) -> tuple[bool | None, int | None]:
        dialer_enabled: bool | None = None
        concurrency_val: int | None = None
        top_toggle = payload.get("dialer_enabled")
        if isinstance(top_toggle, bool):
            dialer_enabled = top_toggle

        raw_delivery = payload.get("delivery")
        if isinstance(raw_delivery, dict):
            merged_deliv = dict(data.get("delivery") or {})
            for key in _DELIVERY_PATCH_KEYS:
                if key in raw_delivery:
                    merged_deliv[key] = raw_delivery[key]
            if "concurrency" in raw_delivery and raw_delivery["concurrency"] is not None:
                try:
                    concurrency_val = max(1, int(raw_delivery["concurrency"]))
                except (TypeError, ValueError):
                    pass
            data["delivery"] = merged_deliv
            nested_toggle = raw_delivery.get("dialer_enabled")
            if isinstance(nested_toggle, bool):
                dialer_enabled = nested_toggle
        return dialer_enabled, concurrency_val

    def patch_campaign(self, campaign_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        existing = self._require_campaign(campaign_id)
        body = payload or {}
        data = existing.model_dump()
        dialer_enabled, concurrency_val = self._apply_delivery_patch(data, body)

        if isinstance(body.get("name"), str) and body["name"].strip():
            data["name"] = body["name"].strip()

        updated = CampaignConfig.model_validate(data)
        self._repo.save(updated)
        if (dialer_enabled is not None or concurrency_val is not None) and self._dialer_toggle is not None:
            self._dialer_toggle.set_campaign_enabled(
                campaign_id,
                enabled=dialer_enabled,
                concurrency=concurrency_val,
            )
        return {"ok": True, "campaign": updated.model_dump()}

    def delete_campaign(self, campaign_id: str) -> dict[str, Any]:
        if len(self._repo.list_all()) <= 1:
            raise HTTPException(status_code=400, detail="Нельзя удалить единственную кампанию")
        if not self._repo.delete(campaign_id):
            raise HTTPException(status_code=404, detail=f"Кампания '{campaign_id}' не найдена")
        self._events.campaign_deleted.emit(CampaignDeleted(campaign_id=campaign_id))
        return {"ok": True, "deleted_campaign_id": campaign_id}

    async def upload_kb_document(
        self,
        campaign_id: str,
        file: UploadFile,
        title: str | None = None,
    ) -> CampaignConfig:
        campaign = self._require_campaign(campaign_id)
        raw_bytes = await file.read()
        try:
            content = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = raw_bytes.decode("cp1251", errors="replace")

        filename = file.filename or "document.md"
        ext = Path(filename).suffix.lower()
        fmt: Literal["markdown", "csv", "json", "text"] = "markdown"
        if ext == ".csv":
            fmt = "csv"
        elif ext == ".json":
            fmt = "json"
        elif ext == ".txt":
            fmt = "text"

        doc = KBDocument(
            id=f"kb-{uuid4().hex[:8]}",
            title=(title or Path(filename).stem).strip() or "Справочник БЗ",
            format=fmt,
            content=content,
        )
        campaign.dialog_kb.kb_documents.append(doc)
        return self._repo.save(campaign)

    async def sync_agent(self, campaign_id: str) -> SyncAgentResponse:
        campaign = self._require_campaign(campaign_id)
        if self._agent_sync is None:
            raise HTTPException(status_code=503, detail="Сервис синхронизации агентов не настроен")
        result = await self._agent_sync.sync_campaign_agent(campaign)
        if result.elevenlabs_agent_id:
            campaign.elevenlabs_agent_id = result.elevenlabs_agent_id
        if result.synced:
            campaign.last_synced_at = utc_now_iso()
        self._repo.save(campaign)
        return result
