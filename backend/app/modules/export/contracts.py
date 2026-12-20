from __future__ import annotations

from typing import Any, TypedDict


REFUSAL_EXPORT_COLUMNS: list[str] = [
    "id",
    "attempt_id",
    "campaign_id",
    "phone",
    "supplier_name",
    "refusal_status",
    "refusal_category",
    "refusal_reason",
    "review_status",
    "manager_note",
    "auto_dial_paused",
    "recording_url",
    "created_at",
]


class FunnelStageGroup(TypedDict):
    stage: str
    count: int
    cards: list[dict[str, Any]]


class FunnelSummaryPayload(TypedDict):
    campaign_id: str | None
    total_calls: int
    total_offers: int
    total_refusals: int
    stages: list[FunnelStageGroup]
    table_columns: list[str]
    table_rows: list[dict[str, Any]]


__all__ = [
    "REFUSAL_EXPORT_COLUMNS",
    "FunnelStageGroup",
    "FunnelSummaryPayload",
]
