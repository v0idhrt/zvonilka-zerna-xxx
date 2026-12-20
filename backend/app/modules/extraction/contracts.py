from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.kernel.outcomes import CallAxes, TechStatusType
from app.modules.calls.contracts import CallRecord, ProvenanceEntry, TranscriptTurn
from app.modules.campaigns.contracts import CampaignConfig


class PostCallAnalysisInput(BaseModel):
    campaign: CampaignConfig
    call: CallRecord
    tech_status: TechStatusType
    transcript: list[TranscriptTurn]
    reference_utc: datetime | None = None


class PostCallAnalysisResult(BaseModel):
    axes: CallAxes
    refusal_reason: str | None = None
    callback_scheduled_at: str | None = None
    callback_scheduled_at_iso: str | None = None
    extracted_fields: dict[str, Any]
    items: list[dict[str, Any]]
    provenance: dict[str, ProvenanceEntry]
