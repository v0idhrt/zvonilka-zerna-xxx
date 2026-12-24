from __future__ import annotations

from app.kernel.json_store import JsonCollection, JsonStore
from app.kernel.outcomes import CallAxes
from app.modules.contacts.contracts import ContactCallOutcomeUpdate, ContactRecord


class ContactsRepository:
    """Typed repository over contacts.json preserving live object identity."""

    def __init__(self, store: JsonStore) -> None:
        self._collection: JsonCollection[ContactRecord] = JsonCollection(
            store,
            "contacts.json",
            ContactRecord,
            key_field="id",
        )

    def list_contacts(self, campaign_id: str | None = None) -> list[ContactRecord]:
        items = self._collection.values()
        if campaign_id:
            items = [c for c in items if c.campaign_id == campaign_id]
        return items

    def find_by_phone(self, phone_e164: str, campaign_id: str) -> ContactRecord | None:
        for contact in self._collection.values():
            if contact.phone == phone_e164 and contact.campaign_id == campaign_id:
                return contact
        return None

    def save(self, contact: ContactRecord) -> ContactRecord:
        return self._collection.save(contact)

    def save_batch(self, contacts: list[ContactRecord]) -> None:
        if not contacts:
            return
        collection = self._collection
        with collection.lock:
            for contact in contacts:
                collection._items[contact.id] = contact
            collection.persist()

    def apply_call_outcome(self, update: ContactCallOutcomeUpdate) -> None:
        collection = self._collection
        matched = False
        with collection.lock:
            for contact in collection.values():
                if contact.phone == update.phone and contact.campaign_id == update.campaign_id:
                    contact.axes = update.axes.model_copy()
                    contact.last_attempt_id = update.attempt_id
                    contact.touch_count += 1
                    sched = update.callback_scheduled_at_iso or update.callback_scheduled_at
                    if sched:
                        contact.next_call_at = sched
                    elif update.axes.next_action in {"complete", "manager_review"}:
                        contact.next_call_at = None
                    if update.axes.next_action == "retry":
                        contact.retry_count += 1
                    if update.supplier_name and not contact.supplier_name:
                        contact.supplier_name = str(update.supplier_name)
                    if update.callback_crop:
                        contact.callback_crop = str(update.callback_crop)
                    matched = True
            if matched:
                collection.persist()

    def apply_refusal_pause(
        self,
        phone: str,
        campaign_id: str,
        axes: CallAxes,
        attempt_id: str,
    ) -> None:
        collection = self._collection
        with collection.lock:
            for contact in collection.values():
                if contact.phone == phone and contact.campaign_id == campaign_id:
                    contact.axes = axes.model_copy()
                    contact.next_call_at = None
                    contact.last_attempt_id = attempt_id
            collection.persist()

    def return_to_queue(self, phone: str, campaign_id: str, now_iso: str) -> None:
        collection = self._collection
        with collection.lock:
            for contact in collection.values():
                if contact.phone == phone and contact.campaign_id == campaign_id:
                    contact.axes.refusal_status = "active"
                    contact.axes.tech_status = "queued"
                    contact.axes.next_action = "retry"
                    contact.next_call_at = now_iso
            collection.persist()

    def cancel_callback(self, phone: str, campaign_id: str) -> ContactRecord | None:
        collection = self._collection
        updated: ContactRecord | None = None
        with collection.lock:
            for contact in collection.values():
                if contact.phone == phone and contact.campaign_id == campaign_id:
                    contact.next_call_at = None
                    if contact.axes.tech_status == "queued":
                        contact.dialer_eligible = False
                        contact.axes.next_action = "complete"
                    elif contact.axes.next_action in {"retry", "callback_evening", "schedule_date"}:
                        contact.axes.next_action = "complete"
                    updated = contact
            if updated is not None:
                collection.persist()
        return updated
