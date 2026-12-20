from __future__ import annotations

from app.kernel.json_store import JsonCollection, JsonStore
from app.modules.calls.contracts import CallRecord


class CallsRepository:
    """Typed repository over calls.json preserving live object identity."""

    def __init__(self, store: JsonStore) -> None:
        self._collection: JsonCollection[CallRecord] = JsonCollection(
            store,
            "calls.json",
            CallRecord,
            key_field="attempt_id",
        )

    def get(self, attempt_id: str) -> CallRecord | None:
        return self._collection.get(attempt_id)

    def save(self, record: CallRecord) -> CallRecord:
        return self._collection.save(record)

    def list_calls(self, campaign_id: str | None = None) -> list[CallRecord]:
        items = self._collection.values()
        if campaign_id:
            items = [c for c in items if c.campaign_id == campaign_id]
        return sorted(items, key=lambda c: c.created_at, reverse=True)

    def list_completed_for_phone(self, phone: str, campaign_id: str) -> list[CallRecord]:
        matched = [
            c
            for c in self._collection.values()
            if c.phone == phone and c.campaign_id == campaign_id and c.completed_at is not None
        ]
        return sorted(matched, key=lambda c: c.created_at, reverse=True)
