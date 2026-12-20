from __future__ import annotations

from app.modules.calls.contracts import CallRecord
from app.modules.contacts.public import ContactRecord
from app.modules.speech.public import (
    build_supplier_greeting_tts,
    format_crop_for_speech_prepositional,
    normalize_supplier_for_speech,
)

_CALLBACK_ACTIONS = frozenset({"schedule_date", "callback_evening"})


def _resolve_supplier_name(
    fallback_supplier: str | None,
    contact: ContactRecord | None,
    history: list[CallRecord],
) -> str:
    return (
        (fallback_supplier or "").strip()
        or (contact.supplier_name if contact and contact.supplier_name else "")
        or next(
            (
                str(c.extracted_fields.get("supplier_name"))
                for c in history
                if c.extracted_fields.get("supplier_name")
            ),
            "",
        )
        or "сельхозпредприятие"
    )


def _resolve_lead_source(
    fallback_lead_source: str | None,
    contact: ContactRecord | None,
    history: list[CallRecord],
) -> str:
    return (
        (fallback_lead_source or "").strip()
        or (contact.lead_source if contact and contact.lead_source else "")
        or next(
            (
                str(c.extracted_fields.get("lead_source"))
                for c in history
                if c.extracted_fields.get("lead_source")
            ),
            "",
        )
        or "неизвестен"
    )


def _resolve_callback_crop(
    contact: ContactRecord | None,
    history: list[CallRecord],
) -> str:
    has_pending_outbound_callback = bool(
        (contact and contact.axes.next_action in _CALLBACK_ACTIONS)
        or (history and history[0].axes.next_action in _CALLBACK_ACTIONS)
    )
    if not has_pending_outbound_callback:
        return ""
    callback_crop = contact.callback_crop if (contact and contact.callback_crop) else ""
    if callback_crop or not history:
        return callback_crop
    last_cb = history[0]
    cb_c = last_cb.extracted_fields.get("callback_crop")
    if cb_c:
        return str(cb_c)
    if last_cb.items and last_cb.items[0].get("crop"):
        return str(last_cb.items[0]["crop"])
    return ""


def _build_touches_summary(history: list[CallRecord]) -> str:
    if not history:
        return "первый звонок"
    last = history[0]
    parts = [f"касаний ранее: {len(history)}", f"последний этап: {last.axes.funnel_stage}"]
    if last.callback_scheduled_at and last.axes.next_action in _CALLBACK_ACTIONS:
        parts.append(f"просили перезвонить: {last.callback_scheduled_at}")
    if last.items:
        crops = ", ".join(str(it.get("crop") or "") for it in last.items if it.get("crop"))
        if crops:
            parts.append(f"обсуждали: {crops}")
    return "; ".join(parts)


def _resolve_stress_override(
    contact: ContactRecord | None,
    fallback_supplier: str | None,
) -> str | None:
    stress_override = (
        contact.supplier_name_stress if (contact and contact.supplier_name_stress) else None
    )
    if (
        stress_override
        and fallback_supplier
        and contact
        and contact.supplier_name
        and fallback_supplier.strip().lower() != contact.supplier_name.strip().lower()
    ):
        return None
    return stress_override


def compose_contact_call_context(
    phone: str,
    contact: ContactRecord | None,
    history: list[CallRecord],
    *,
    tts_model: str,
    fallback_supplier: str | None = None,
    fallback_lead_source: str | None = None,
) -> dict[str, str]:
    """Builds dynamicVariables context from contact card + confirmed outbound callback history."""
    supplier_name = _resolve_supplier_name(fallback_supplier, contact, history)
    lead_source = _resolve_lead_source(fallback_lead_source, contact, history)
    callback_crop = _resolve_callback_crop(contact, history)
    summary = _build_touches_summary(history)
    stress_override = _resolve_stress_override(contact, fallback_supplier)

    supplier_name_tts = normalize_supplier_for_speech(
        supplier_name,
        tts_model=tts_model,
        stress_override=stress_override,
    )
    supplier_greeting_tts = build_supplier_greeting_tts(
        supplier_name,
        tts_model=tts_model,
        stress_override=stress_override,
    )
    callback_crop_spoken = (
        format_crop_for_speech_prepositional(callback_crop) if callback_crop else ""
    )

    return {
        "caller_phone": phone,
        "supplier_name": supplier_name,
        "supplier_name_tts": supplier_name_tts or "сельхозпредприятие",
        "supplier_greeting_tts": supplier_greeting_tts,
        "lead_source": lead_source,
        "callback_crop": callback_crop,
        "callback_crop_spoken": callback_crop_spoken,
        "previous_touches_summary": summary,
    }
