from __future__ import annotations

from app.modules.calls.public import CallRecord, RefusalRecord
from app.modules.campaigns.public import CampaignConfig
from app.modules.contacts.public import ContactRecord
from app.modules.workspace.domain.call_projection import (
    extract_refusal_quote,
    project_call,
    project_contact,
)
from app.modules.workspace.domain.campaign_projection import project_campaign
from app.modules.workspace.domain.constants import DEFAULT_DIALER_STATE, PROFILE, Row
from app.modules.workspace.domain.mobile_queue import project_mobile_queue
from app.modules.workspace.domain.primitives import (
    ensure_workspace_shape,
    index_rows,
    local_time,
    phone_key,
    upsert_row,
)


def _add_projected_contact(
    campaign_id: str,
    number: str,
    updated: str,
    fields: Row,
    *,
    rows: dict[str, dict[str, Row]],
    by_phone: dict[str, Row],
    backend_contacts: dict[tuple[str, str], ContactRecord],
    audiences: dict[str, dict[str, None]],
    list_contacts: dict[str, None],
) -> Row:
    existing = backend_contacts.get((campaign_id, phone_key(number)))
    supplier = fields.get("supplier_name") or (existing.supplier_name if existing else None)
    name = fields.get("contact_name") or supplier or (existing.contact_name if existing else None)
    region = fields.get("region") or fields.get("region_district") or (existing.region if existing else None)
    contact = project_contact(
        rows,
        by_phone,
        number,
        updated,
        name=name or "",
        supplier=supplier or "",
        region=region or "",
    )
    if not contact.get("archived"):
        if campaign_id in audiences:
            audiences[campaign_id][contact["id"]] = None
        list_contacts[contact["id"]] = None
    return contact


def _overlay_calls(
    db: Row,
    rows: dict[str, dict[str, Row]],
    versions: dict[str, Row],
    configs: dict[str, Row],
    audiences: dict[str, dict[str, None]],
    *,
    calls: list[CallRecord],
    phone: Row,
    now: str,
    by_phone: dict[str, Row],
    backend_contacts: dict[tuple[str, str], ContactRecord],
    list_contacts: dict[str, None],
    dialer_states: dict[str, Row],
    default_voice_id: str,
    default_tts_speed: float,
) -> tuple[dict[str, Row], int]:
    voice = db["voice"]
    results = {r["call"]: r for r in voice["results"]}
    active_calls = 0
    for call in reversed(calls):
        version = configs.get(call.campaign_id)
        if not version:
            # Deleting a backend campaign keeps its call history.
            archived = CampaignConfig(
                id=call.campaign_id,
                name=call.campaign_id,
                dialog_kb={"agent_name": "", "company_name": "", "role": "", "goal": "", "first_message": ""},
                schema_config={},
                funnel_rules={},
            )
            state = dialer_states.get(call.campaign_id, dict(DEFAULT_DIALER_STATE))
            version = configs[call.campaign_id] = project_campaign(
                archived,
                db,
                rows,
                versions,
                phone,
                now,
                dialer_state=state,
                default_voice_id=default_voice_id,
                default_tts_speed=default_tts_speed,
            )
            audiences[call.campaign_id] = dict.fromkeys(version["config"]["contacts"])
        updated = local_time(call.completed_at or call.created_at, version["config"]["zone"])
        contact = _add_projected_contact(
            call.campaign_id,
            call.phone,
            updated,
            call.extracted_fields,
            rows=rows,
            by_phone=by_phone,
            backend_contacts=backend_contacts,
            audiences=audiences,
            list_contacts=list_contacts,
        )
        active_calls += project_call(call, version, contact, rows["calls"], voice["attempts"], results)
    return results, active_calls


def _overlay_refusals(
    refusals: list[RefusalRecord],
    call_lookup: dict[str, CallRecord],
    *,
    rows: dict[str, dict[str, Row]],
    by_phone: dict[str, Row],
    backend_contacts: dict[tuple[str, str], ContactRecord],
    audiences: dict[str, dict[str, None]],
    list_contacts: dict[str, None],
) -> None:
    for refusal in refusals:
        call = call_lookup.get(refusal.attempt_id)
        call_row = rows["calls"].get(refusal.attempt_id, {})
        contact = rows["contacts"].get(call_row.get("contact")) or _add_projected_contact(
            refusal.campaign_id,
            refusal.phone,
            local_time(refusal.updated_at or refusal.created_at),
            {"supplier_name": refusal.supplier_name, **refusal.extracted_fields},
            rows=rows,
            by_phone=by_phone,
            backend_contacts=backend_contacts,
            audiences=audiences,
            list_contacts=list_contacts,
        )
        upsert_row(
            rows["refusals"],
            refusal.id,
            contact=contact["id"],
            phone=contact["phone"],
            campaign=refusal.campaign_id,
            call=refusal.attempt_id,
            decision=refusal.refusal_status,
            reason=refusal.refusal_reason,
            quote=extract_refusal_quote(refusal, call),
            checked="Проверено" if refusal.review_status != "pending" else "",
            review="returned_to_queue" if refusal.review_status == "returned_to_queue" else "",
        )


def _finalize_overlay(
    db: Row,
    rows: dict[str, dict[str, Row]],
    configs: dict[str, Row],
    audiences: dict[str, dict[str, None]],
    first_list: Row,
    list_contacts: dict[str, None],
    managed_profiles: list[Row],
    results: dict[str, Row],
    versions: dict[str, Row],
    now: str,
) -> Row:
    voice = db["voice"]
    for campaign_id, ids in audiences.items():
        contact_ids = list(ids)
        configs[campaign_id]["config"]["contacts"] = contact_ids
        rows["campaigns"][campaign_id]["audience"] = ",".join(contact_ids)
    if first_list["contacts"] != list(list_contacts):
        first_list.update(contacts=list(list_contacts), updated=now)
    for key in ("campaigns", "agents", "contacts", "companies"):
        db[key] = list(rows[key].values())
    managed_ids = {row["id"] for row in managed_profiles}
    db["telephony"] = [
        *managed_profiles,
        *(r for key, r in rows["telephony"].items() if key not in managed_ids),
    ]
    db["calls"] = sorted(rows["calls"].values(), key=lambda row: row.get("created", ""), reverse=True)
    for key in ("knowledge", "tools", "refusals"):
        voice[key] = list(rows[key].values())
    voice["results"] = list(results.values())
    voice["versions"] = list(versions.values())
    return db


def apply_backend_overlay(
    db: Row, profiles: list[Row], meta: Row,
    *, campaigns: list[CampaignConfig], contacts: list[ContactRecord],
    calls: list[CallRecord], refusals: list[RefusalRecord], dialer_states: dict[str, Row],
    default_voice_id: str, default_tts_speed: float, now_iso: str,
) -> Row:
    db = ensure_workspace_shape(db)
    voice = db["voice"]
    rows = {key: index_rows(db[key]) for key in ("campaigns", "agents", "contacts", "companies", "calls", "telephony")}
    rows.update({key: index_rows(voice[key]) for key in ("knowledge", "tools", "refusals")})
    managed = {
        profile["id"]: upsert_row(rows["telephony"], profile["id"], **{k: v for k, v in profile.items() if k != "id"})
        for profile in profiles
        if profile.get("id")
    }
    managed_profiles = list(managed.values())
    phone = managed.get(PROFILE) or next(iter(managed.values()), {})
    now = local_time(now_iso)
    versions = index_rows(voice["versions"])
    configs = {
        cam.id: project_campaign(
            cam, db, rows, versions,
            rows["telephony"].get(cam.delivery.provider) or phone, now,
            dialer_state=dialer_states.get(cam.id, dict(DEFAULT_DIALER_STATE)),
            default_voice_id=default_voice_id, default_tts_speed=default_tts_speed,
        )
        for cam in campaigns
    }
    by_phone = {phone_key(row["phone"]): row for row in rows["contacts"].values() if row.get("phone")}
    backend_contacts = {(contact.campaign_id, phone_key(contact.phone)): contact for contact in contacts}
    if not voice["lists"]:
        voice["lists"].append({"id": "base", "name": "Поставщики", "contacts": [], "updated": now})
    first_list = next((lst for lst in voice["lists"] if lst.get("id") == "base"), voice["lists"][-1])
    list_contacts = dict.fromkeys(first_list["contacts"])
    audiences = {key: dict.fromkeys(v["config"]["contacts"]) for key, v in configs.items()}

    for contact in backend_contacts.values():
        version = configs.get(contact.campaign_id)
        zone = version["config"]["zone"] if version else "Europe/Moscow"
        _add_projected_contact(
            contact.campaign_id, contact.phone, local_time(contact.created_at, zone),
            {"contact_name": contact.contact_name}, rows=rows, by_phone=by_phone,
            backend_contacts=backend_contacts, audiences=audiences, list_contacts=list_contacts,
        )

    results, active_calls = _overlay_calls(
        db, rows, versions, configs, audiences, calls=calls, phone=phone, now=now,
        by_phone=by_phone, backend_contacts=backend_contacts, list_contacts=list_contacts,
        dialer_states=dialer_states, default_voice_id=default_voice_id, default_tts_speed=default_tts_speed,
    )
    meta["active_calls"] = active_calls
    _overlay_refusals(
        refusals, {call.attempt_id: call for call in calls}, rows=rows, by_phone=by_phone,
        backend_contacts=backend_contacts, audiences=audiences, list_contacts=list_contacts,
    )
    project_mobile_queue(voice, campaigns, contacts, rows, configs, audiences)
    return _finalize_overlay(
        db, rows, configs, audiences, first_list, list_contacts, managed_profiles, results, versions, now,
    )
