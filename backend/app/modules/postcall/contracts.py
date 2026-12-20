from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.kernel.outcomes import TechStatusType
from app.modules.calls.contracts import TranscriptTurn


class WebRTCSessionRequest(BaseModel):
    campaign_id: str = "agro-procurement-default"
    supplier_name: str | None = None
    phone: str = "+79990000000"
    lead_source: str | None = None
    auto_sync: bool = True
    fresh_call: bool = False


class WebRTCSessionResponse(BaseModel):
    attempt_id: str
    campaign_id: str
    mode: Literal["live", "mock_no_key"]
    elevenlabs_agent_id: str | None = None
    conversation_token: str | None = None
    signed_url: str | None = None
    client_tools: list[str]
    dynamic_variables: dict[str, str] = Field(default_factory=dict)
    error: str | None = None


class CallCompleteRequest(BaseModel):
    elevenlabs_conversation_id: str | None = None
    tech_status: TechStatusType = "answered"
    recording_url: str | None = None
    transcript: list[TranscriptTurn] = Field(default_factory=list)


class CallSimulateRequest(BaseModel):
    scenario: Literal[
        "agro_multi_item_correction",
        "slot_conflict_409",
        "refusal_do_not_call",
        "callback_evening",
    ] = "agro_multi_item_correction"
    campaign_id: str = "agro-procurement-default"
