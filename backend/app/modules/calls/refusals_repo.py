from __future__ import annotations

from app.kernel.json_store import JsonCollection, JsonStore
from app.modules.calls.contracts import RefusalRecord


class RefusalsRepository:
    """Typed repository over refusals.json preserving live object identity."""

    def __init__(self, store: JsonStore) -> None:
        self._collection: JsonCollection[RefusalRecord] = JsonCollection(
            store,
            "refusals.json",
            RefusalRecord,
            key_field="id",
        )

    def get(self, refusal_id: str) -> RefusalRecord | None:
        return self._collection.get(refusal_id)

    def save(self, record: RefusalRecord) -> RefusalRecord:
        return self._collection.save(record)

    def list_refusals(self, campaign_id: str | None = None) -> list[RefusalRecord]:
        items = self._collection.values()
        if campaign_id:
            items = [r for r in items if r.campaign_id == campaign_id]
        return sorted(
            items,
            key=lambda r: r.updated_at or r.created_at,
            reverse=True,
        )

    def find_by_phone(self, phone: str, campaign_id: str) -> RefusalRecord | None:
        for record in self._collection.values():
            if record.phone == phone and record.campaign_id == campaign_id:
                return record
        return None

    def find_active_stop(self, phone: str, campaign_id: str) -> RefusalRecord | None:
        for record in self._collection.values():
            if (
                record.phone == phone
                and record.campaign_id == campaign_id
                and record.auto_dial_paused
                and record.review_status != "returned_to_queue"
            ):
                return record
        return None
