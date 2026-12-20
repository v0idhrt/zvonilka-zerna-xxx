"""Rebuild mobile queue rows from persisted outcomes, including scheduled callbacks."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.modules.campaigns.public import CampaignConfig
from app.modules.contacts.public import ContactRecord
from app.modules.workspace.domain.constants import ASTERISK_MOBILE_PROFILE, Row
from app.modules.workspace.domain.primitives import local_time, phone_key


def scheduled_start(c: Row, zone: str) -> str | None:
    if not c.get("schedule"):
        return None
    start = datetime.fromisoformat(c["schedule"])
    if start.tzinfo is None:
        start = start.replace(tzinfo=ZoneInfo(zone))
    return start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def project_mobile_queue(
    voice: Row, campaigns: list[CampaignConfig], contacts: list[ContactRecord],
    rows: dict[str, dict[str, Row]], configs: dict[str, Row], audiences: dict[str, dict[str, None]],
) -> None:
    mobile = {c.id: c.delivery for c in campaigns if c.delivery.provider == ASTERISK_MOBILE_PROFILE}
    if not mobile:
        return
    queue = [q for q in voice["queue"] if q["campaign"] not in mobile]
    selected = {}
    pending = set()
    touched = set()
    for cid in mobile:
        # Historical calls may add directory entries, but never expand a published audience.
        ids = configs[cid]["config"]["contacts"]
        audiences[cid] = dict.fromkeys(ids)
        for key in ids:
            row = rows["contacts"].get(key)
            if row:
                selected.setdefault((cid, phone_key(row.get("phone", ""))), key)
    for contact in contacts:
        cid = contact.campaign_id
        key = selected.get((cid, phone_key(contact.phone)))
        axes = contact.axes
        if not key or not contact.dialer_eligible or axes.refusal_status != "active":
            continue
        if contact.touch_count:
            touched.add(cid)
        if axes.tech_status in {"dialing", "ringing"}:
            pending.add(cid)
            continue
        if axes.tech_status == "queued":
            kind = "Первичный"
        elif axes.next_action == "retry" and contact.retry_count <= mobile[cid].max_retries:
            kind = "Повтор"
        elif axes.next_action in {"schedule_date", "callback_evening"} and contact.next_call_at:
            kind = "Перезвон"
        else:
            continue
        pending.add(cid)
        queue.append({
            "id": f"mobile-{contact.id}", "campaign": cid, "contact": key, "type": kind,
            "attempt": contact.touch_count + 1, "reason": "Запуск" if kind == "Первичный" else axes.tech_status,
            "due": local_time(contact.next_call_at or contact.created_at, mobile[cid].timezone),
            "previous": contact.last_attempt_id or "",
        })
    for cid in mobile.keys() - pending:
        row = rows["campaigns"][cid]
        if row["status"] in {"Активна", "Ожидает перезвонов"} or (cid in touched and row["status"] == "На паузе"):
            row["status"] = "Завершена"
    voice["queue"] = queue
