from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.kernel.outcomes import (
    CallAxes,
    NextActionType,
    RefusalStatusType,
    TechStatusType,
)


class TranscriptTurn(BaseModel):
    role: Literal["agent", "user", "system"] = "user"
    text: str
    timestamp_sec: float = 0.0

    @field_validator("timestamp_sec", mode="before")
    @classmethod
    def normalize_timestamp(cls, value: Any) -> float:
        if value is None:
            return 0.0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: Any) -> str:
        if not isinstance(value, str):
            return "user"
        low = value.strip().lower()
        if low in {"agent", "assistant", "ai", "bot"}:
            return "agent"
        if low in {"system"}:
            return "system"
        return "user"


class ProvenanceEntry(BaseModel):
    source_type: Literal["transcript_quote", "tool_call"]
    quote: str | None = None
    timestamp_sec: float | None = None
    tool_call_id: str | None = None


class ToolCallLog(BaseModel):
    tool_call_id: str
    tool_name: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    http_status: int
    conflict: bool = False
    idempotency_key: str | None = None
    deduplicated: bool = False
    latency_ms: int = 0
    result: Any = None
    agent_text: str = ""
    timestamp: str


class CallRecord(BaseModel):
    attempt_id: str
    campaign_id: str
    phone: str
    created_at: str
    completed_at: str | None = None
    elevenlabs_conversation_id: str | None = None
    recording_url: str | None = None
    axes: CallAxes = Field(default_factory=CallAxes)
    refusal_reason: str | None = None
    callback_scheduled_at: str | None = None
    callback_scheduled_at_iso: str | None = None
    post_call_webhook_status: str | None = None
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    items: list[dict[str, Any]] = Field(default_factory=list)
    provenance: dict[str, ProvenanceEntry] = Field(default_factory=dict)
    transcript: list[TranscriptTurn] = Field(default_factory=list)
    tool_calls: list[ToolCallLog] = Field(default_factory=list)


RefusalReviewStatusType = Literal["pending", "confirmed_stop", "returned_to_queue"]


class RefusalRecord(BaseModel):
    id: str
    attempt_id: str
    campaign_id: str
    phone: str
    supplier_name: str | None = None
    refusal_status: Literal["refused_non_target", "refused_do_not_call"]
    refusal_category: Literal["Нецелевой", "Не звоните"]
    refusal_reason: str
    reason: str | None = None
    axes: CallAxes | None = None
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    auto_dial_paused: bool = True
    review_status: RefusalReviewStatusType = "pending"
    manager_note: str | None = None
    recording_url: str | None = None
    transcript: list[TranscriptTurn] = Field(default_factory=list)
    created_at: str
    updated_at: str | None = None


class RefusalReviewRequest(BaseModel):
    review_status: RefusalReviewStatusType
    manager_note: str | None = None


__all__ = [
    "CallAxes",
    "TechStatusType",
    "NextActionType",
    "RefusalStatusType",
    "TranscriptTurn",
    "ProvenanceEntry",
    "ToolCallLog",
    "CallRecord",
    "RefusalReviewStatusType",
    "RefusalRecord",
    "RefusalReviewRequest",
]
