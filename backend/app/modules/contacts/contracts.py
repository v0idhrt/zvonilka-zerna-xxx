from __future__ import annotations

from pydantic import BaseModel, Field

from app.kernel.outcomes import CallAxes


class ContactRecord(BaseModel):
    id: str
    campaign_id: str = "agro-procurement-default"
    phone: str
    raw_phone: str
    supplier_name: str | None = None
    supplier_name_stress: str | None = None
    contact_name: str | None = None
    region: str | None = None
    lead_source: str | None = None
    callback_crop: str | None = None
    notes: str | None = None
    dialer_eligible: bool = True
    axes: CallAxes = Field(default_factory=CallAxes)
    retry_count: int = 0
    next_call_at: str | None = None
    last_attempt_id: str | None = None
    touch_count: int = 0
    created_at: str


class CSVImportJsonRequest(BaseModel):
    csv_text: str
    campaign_id: str = "agro-procurement-default"


class CSVImportResponse(BaseModel):
    imported: list[ContactRecord]
    duplicates_skipped: int
    invalid_skipped: int


class ContactCallOutcomeUpdate(BaseModel):
    attempt_id: str
    campaign_id: str
    phone: str
    axes: CallAxes
    callback_scheduled_at: str | None = None
    callback_scheduled_at_iso: str | None = None
    supplier_name: str | None = None
    callback_crop: str | None = None


class CancelCallbackRequest(BaseModel):
    campaign_id: str
    phone: str
