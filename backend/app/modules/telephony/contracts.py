from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, model_validator

from app.kernel.outcomes import TechStatusType
from app.modules.calls.public import CallRecord, TranscriptTurn
from app.modules.campaigns.public import CampaignConfig

VOXIMPLANT_API_BASE = "https://api.voximplant.com/platform_api"

TelephonyProvider = Literal["voximplant_ru", "asterisk"]

CallEventType = Literal[
    "dialing",
    "ringing",
    "answered",
    "busy",
    "no_answer",
    "rejected",
    "failed",
    "completed",
    "silence_timeout",
]


class VoximplantDialRequest(BaseModel):
    campaign_id: str = "agro-procurement-default"
    to: str
    caller_id: str | None = None
    supplier_name: str | None = None
    lead_source: str | None = None
    attempt_id: str | None = None
    allow_stop_list_override: bool = False


class VoximplantHangupRequest(BaseModel):
    attempt_id: str = ""
    call_id: str | None = None
    reason: str = "operator_hangup"

    @model_validator(mode="after")
    def ensure_target_call_id(self) -> "VoximplantHangupRequest":
        resolved = (self.attempt_id or self.call_id or "").strip()
        if not resolved:
            raise ValueError("Укажите attempt_id или call_id")
        self.attempt_id = resolved
        return self


class VoximplantCallEventRequest(BaseModel):
    event_id: str
    attempt_id: str
    campaign_id: str = "agro-procurement-default"
    event_type: CallEventType
    phone: str | None = None
    elevenlabs_conversation_id: str | None = None
    recording_url: str | None = None
    transcript: list[TranscriptTurn] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AsteriskDialRequest(BaseModel):
    campaign_id: str = "agro-procurement-default"
    to: str
    caller_id: str | None = None
    supplier_name: str | None = None
    lead_source: str | None = None
    attempt_id: str | None = None
    allow_stop_list_override: bool = False
    endpoint_override: str | None = None


class AsteriskHangupRequest(BaseModel):
    attempt_id: str = ""
    call_id: str | None = None
    channel_id: str | None = None
    reason: str = "operator_hangup"

    @model_validator(mode="after")
    def ensure_target_call_id(self) -> "AsteriskHangupRequest":
        from_channel = (self.channel_id or "").removeprefix("ast-")
        resolved = (self.attempt_id or self.call_id or from_channel).strip()
        if not resolved:
            raise ValueError("Укажите attempt_id, call_id или channel_id")
        self.attempt_id = resolved
        return self


class AsteriskCallEventRequest(BaseModel):
    event_id: str
    attempt_id: str
    campaign_id: str = "agro-procurement-default"
    event_type: CallEventType
    phone: str | None = None
    channel_id: str | None = None
    cause: int | None = None
    cause_txt: str | None = None
    elevenlabs_conversation_id: str | None = None
    recording_url: str | None = None
    transcript: list[TranscriptTurn] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class UnifiedDialRequest(AsteriskDialRequest):
    provider: TelephonyProvider | None = None


class UnifiedHangupRequest(AsteriskHangupRequest):
    provider: TelephonyProvider | None = None


class PostcallCompletePort(Protocol):
    async def complete_from_telephony(
        self,
        call: CallRecord,
        campaign: CampaignConfig,
        *,
        elevenlabs_conversation_id: str | None,
        tech_status: TechStatusType,
        recording_url: str | None,
        transcript: list[TranscriptTurn],
    ) -> CallRecord: ...
