from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from app.kernel.clock import utc_now_iso
from app.kernel.idempotency import IdempotencyStore
from app.kernel.outcomes import TechStatusType
from app.modules.calls.public import CallRecord, CallsService
from app.modules.campaigns.public import CampaignConfig
from app.modules.contacts.public import ContactCallOutcomeUpdate, ContactsService
from app.modules.speech.public import normalize_phone_e164
from app.modules.telephony.contracts import (
    AsteriskCallEventRequest,
    PostcallCompletePort,
    TelephonyProvider,
    VoximplantCallEventRequest,
)

CallEventPayload = VoximplantCallEventRequest | AsteriskCallEventRequest


def build_contact_outcome_update(call: CallRecord) -> ContactCallOutcomeUpdate:
    supplier = call.extracted_fields.get("supplier_name")
    crop = call.extracted_fields.get("callback_crop")
    if not crop and call.items:
        crop = call.items[0].get("crop")
    return ContactCallOutcomeUpdate(
        attempt_id=call.attempt_id,
        campaign_id=call.campaign_id,
        phone=call.phone,
        axes=call.axes,
        callback_scheduled_at=call.callback_scheduled_at,
        callback_scheduled_at_iso=call.callback_scheduled_at_iso,
        supplier_name=str(supplier) if supplier else None,
        callback_crop=str(crop) if crop else None,
    )


def mark_call_hung_up(
    call: CallRecord,
    *,
    calls: CallsService,
    contacts: ContactsService,
) -> None:
    if call.completed_at is not None:
        return
    if call.axes.tech_status in {"queued", "dialing", "ringing"}:
        call.axes.tech_status = "rejected"
    call.completed_at = call.completed_at or call.created_at
    calls.save_call(call)
    contacts.apply_call_outcome(build_contact_outcome_update(call))


def mark_call_failed(
    call: CallRecord,
    *,
    calls: CallsService,
    contacts: ContactsService,
) -> None:
    if call.completed_at is not None:
        return
    call.axes.tech_status = "failed"
    call.completed_at = utc_now_iso()
    calls.save_call(call)
    contacts.apply_call_outcome(build_contact_outcome_update(call))


async def run_provider_dial(
    call: CallRecord,
    dial_coro: Awaitable[dict[str, Any]],
    *,
    calls: CallsService,
    contacts: ContactsService,
) -> dict[str, Any]:
    try:
        response = await dial_coro
    except Exception:
        mark_call_failed(call, calls=calls, contacts=contacts)
        raise
    if "error" in response:
        mark_call_failed(call, calls=calls, contacts=contacts)
    return response


async def _complete_call(
    call: CallRecord,
    campaign: CampaignConfig,
    event: CallEventPayload,
    tech_status: TechStatusType,
    *,
    calls: CallsService,
    contacts: ContactsService,
    postcall_port: PostcallCompletePort | None,
) -> CallRecord:
    if postcall_port is not None:
        completed = await postcall_port.complete_from_telephony(
            call,
            campaign,
            elevenlabs_conversation_id=event.elevenlabs_conversation_id,
            tech_status=tech_status,
            recording_url=event.recording_url,
            transcript=event.transcript,
        )
        return calls.save_call(completed)
    call.axes.tech_status = tech_status
    call.completed_at = utc_now_iso()
    if event.transcript:
        call.transcript = list(event.transcript)
    calls.save_call(call)
    contacts.apply_call_outcome(build_contact_outcome_update(call))
    return call


async def process_call_event(
    event: CallEventPayload,
    campaign: CampaignConfig,
    *,
    calls: CallsService,
    contacts: ContactsService,
    idempotency: IdempotencyStore,
    postcall_port: PostcallCompletePort | None,
    provider: TelephonyProvider,
) -> dict[str, Any]:
    dedup_key = f"{event.attempt_id}:{event.event_id}"
    is_asterisk = provider == "asterisk"
    cached = (
        idempotency.get_asterisk_event(dedup_key)
        if is_asterisk
        else idempotency.get_voximplant_event(dedup_key)
    )
    if cached is not None:
        existing_call = calls.get_call(event.attempt_id)
        return {
            "ok": True,
            "deduplicated": True,
            "event_id": event.event_id,
            "attempt_id": event.attempt_id,
            "event_type": event.event_type,
            "axes": existing_call.axes.model_dump() if existing_call else cached.get("axes"),
        }

    call = calls.get_call(event.attempt_id)
    if call is None:
        phone = normalize_phone_e164(event.phone or "") or (event.phone or "+79990000000")
        call = calls.create_call_session(
            campaign=campaign,
            phone=phone,
            attempt_id=event.attempt_id,
            tech_status="dialing",
        )
    if event.recording_url:
        call.recording_url = event.recording_url
    if event.elevenlabs_conversation_id:
        call.elevenlabs_conversation_id = event.elevenlabs_conversation_id

    if event.event_type in {"dialing", "ringing", "answered"}:
        call.axes.tech_status = event.event_type  # type: ignore[assignment]
        calls.save_call(call)
    elif event.event_type in {"busy", "no_answer", "rejected", "failed"}:
        call = await _complete_call(
            call, campaign, event, event.event_type, calls=calls, contacts=contacts,
            postcall_port=postcall_port,
        )
    elif event.event_type == "silence_timeout":
        has_user_speech = any(
            turn.role == "user" and turn.text.strip()
            for turn in (event.transcript or call.transcript)
        )
        call = await _complete_call(
            call, campaign, event, "answered" if has_user_speech else "no_answer",
            calls=calls, contacts=contacts, postcall_port=postcall_port,
        )
    elif event.event_type == "completed":
        call = await _complete_call(
            call, campaign, event, "answered", calls=calls, contacts=contacts,
            postcall_port=postcall_port,
        )

    result_summary = {
        "event_id": event.event_id,
        "attempt_id": call.attempt_id,
        "event_type": event.event_type,
        "axes": call.axes.model_dump(),
    }
    if is_asterisk:
        idempotency.set_asterisk_event(dedup_key, result_summary)
    else:
        idempotency.set_voximplant_event(dedup_key, result_summary)
    return {"ok": True, "deduplicated": False, **result_summary}
