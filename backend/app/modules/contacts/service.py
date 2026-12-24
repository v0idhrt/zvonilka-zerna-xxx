from __future__ import annotations

from app.kernel.clock import utc_now_iso
from app.kernel.outcomes import CallAxes
from app.modules.contacts.contracts import (
    ContactCallOutcomeUpdate,
    ContactRecord,
    CSVImportResponse,
)
from app.modules.contacts.domain.csv_parser import parse_contacts_csv
from app.modules.contacts.repo import ContactsRepository
from app.modules.speech.public import normalize_phone_e164

_DEFAULT_CAMPAIGN_ID = "agro-procurement-default"


class ContactsService:
    def __init__(self, repo: ContactsRepository) -> None:
        self._repo = repo

    def list_contacts(self, campaign_id: str | None = None) -> list[ContactRecord]:
        return self._repo.list_contacts(campaign_id=campaign_id)

    def find_by_phone(self, phone_e164: str, campaign_id: str) -> ContactRecord | None:
        return self._repo.find_by_phone(phone_e164, campaign_id)

    def save_contact(self, contact: ContactRecord) -> ContactRecord:
        return self._repo.save(contact)

    def save_contacts_batch(self, contacts: list[ContactRecord]) -> None:
        self._repo.save_batch(contacts)

    def import_csv_text(
        self,
        csv_text: str,
        campaign_id: str = _DEFAULT_CAMPAIGN_ID,
    ) -> CSVImportResponse:
        existing_phones = {
            contact.phone for contact in self._repo.list_contacts(campaign_id=campaign_id)
        }
        response, contacts = parse_contacts_csv(
            csv_text,
            existing_phones,
            campaign_id,
            now_iso=utc_now_iso(),
        )
        if contacts:
            self._repo.save_batch(contacts)
        return response

    def apply_call_outcome(self, update: ContactCallOutcomeUpdate) -> None:
        self._repo.apply_call_outcome(update)

    def apply_refusal_pause(
        self,
        phone: str,
        campaign_id: str,
        axes: CallAxes,
        attempt_id: str,
    ) -> None:
        self._repo.apply_refusal_pause(phone, campaign_id, axes, attempt_id)

    def return_to_queue(self, phone: str, campaign_id: str) -> None:
        self._repo.return_to_queue(phone, campaign_id, utc_now_iso())

    def cancel_callback(self, phone: str, campaign_id: str) -> ContactRecord | None:
        normalized = normalize_phone_e164(phone) or phone.strip()
        return self._repo.cancel_callback(normalized, campaign_id)
