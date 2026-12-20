from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel

from app.modules.campaigns.public import CampaignConfig

DEFAULT_CAMPAIGN_DIALER_STATE: dict[str, Any] = {
    "enabled": False,
    "concurrency": 1,
    "last_tick_at": None,
    "total_dialed": 0,
    "last_error": None,
}


class DialerStartRequest(BaseModel):
    concurrency: int | None = None


class DialerTickRequest(BaseModel):
    max_calls: int | None = None
    force_ignore_window: bool = False


class OutboundDialPort(Protocol):
    async def dial_contact(
        self,
        *,
        campaign: CampaignConfig,
        to: str,
        caller_id: str | None,
        supplier_name: str | None,
        lead_source: str | None,
        attempt_id: str,
    ) -> dict[str, Any]: ...
