from __future__ import annotations

import re

from app.modules.campaigns.public import CampaignConfig
from app.modules.contacts.public import ContactRecord
from app.modules.speech.public import normalize_phone_e164
from app.modules.workspace.domain.constants import ASTERISK_MOBILE_PROFILE, Row
from app.modules.workspace.domain.mobile_queue import scheduled_start
from app.modules.workspace.domain.primitives import index_rows, phone_key, stable_id


def compile_contacts(
    campaign: CampaignConfig,
    c: Row,
    db: Row,
    current_contacts: list[ContactRecord],
    refusals: list[Row],
    *,
    now_iso: str,
) -> list[ContactRecord]:
    companies = index_rows(db["companies"])
    contacts = index_rows(db["contacts"])
    by_phone = {phone_key(contact.phone): contact for contact in reversed(current_contacts)}
    profile = index_rows(db["telephony"]).get(c.get("profile"), {})
    stopped = {phone_key(phone) for phone in re.split(r"[,;\s]+", profile.get("stop", "")) if phone}
    stopped.update(
        phone_key(f["phone"])
        for f in refusals
        if not f.get("review")
        and (f.get("decision") == "refused_do_not_call" or f.get("campaign") == campaign.id)
    )
    mobile = campaign.delivery.provider == ASTERISK_MOBILE_PROFILE
    start = scheduled_start(c, campaign.delivery.timezone) if mobile else None
    pending: dict[str, ContactRecord] = {}
    for key in c.get("contacts", []):
        contact = contacts.get(key)
        if not contact or not (phone := normalize_phone_e164(contact.get("phone", ""))) or phone in pending:
            continue
        company = companies.get(contact.get("company"), {})
        existing = by_phone.get(phone)
        values = {
            "phone": phone,
            "raw_phone": contact["phone"],
            "supplier_name": company.get("name") or (existing.supplier_name if existing else None),
            "contact_name": contact.get("name") or (existing.contact_name if existing else None),
            "region": company.get("region") or (existing.region if existing else None),
            "dialer_eligible": (
                contact.get("consent") == "Да"
                and contact.get("status", "Доступен") == "Доступен"
                and not contact.get("archived")
                and not company.get("archived")
                and phone not in stopped
            ),
        }
        if mobile and (not existing or existing.axes.tech_status == "queued"):
            values["next_call_at"] = start
        pending[phone] = (
            existing.model_copy(update=values)
            if existing
            else ContactRecord(
                id=stable_id("ui-contact", f"{campaign.id}:{phone}"),
                campaign_id=campaign.id,
                created_at=now_iso,
                **values,
            )
        )
    if not mobile:
        return list(pending.values())
    updates = {record.id: record for record in pending.values()}
    for record in current_contacts:
        if record.id in updates:
            continue
        if phone_key(record.phone) in pending or record.dialer_eligible:
            updates[record.id] = record.model_copy(update={"dialer_eligible": False})
    return list(updates.values())
