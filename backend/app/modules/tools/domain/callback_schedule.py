from __future__ import annotations

from datetime import datetime
from typing import Any

from app.modules.calls.public import CallRecord, ProvenanceEntry
from app.modules.campaigns.public import CampaignConfig
from app.modules.extraction.public import resolve_callback_iso


def _record_callback_provenance(
    call: CallRecord,
    field_name: str,
    value: str,
    tool_call_id: str,
) -> None:
    if field_name not in call.extracted_fields:
        return
    call.extracted_fields[field_name] = value
    call.provenance[f"extracted_fields.{field_name}"] = ProvenanceEntry(
        source_type="tool_call",
        quote=None,
        timestamp_sec=None,
        tool_call_id=tool_call_id,
    )


def _callback_agent_text(
    callback_at: str,
    callback_iso: str,
    callback_crop: str | None,
    reason: str | None,
) -> str:
    crop_part = f", культура: {callback_crop}" if callback_crop else ""
    reason_part = f", причина: {reason}" if reason else ""
    return (
        f"OK (200): Перезвон зафиксирован на «{callback_at}» ({callback_iso})"
        f"{crop_part}{reason_part}. "
        "Если ты уже озвучил(а) время и попрощался(-ась) — НЕ повторяй фразу повторно и сразу вызывай end_call "
        "(с пустым system__message_to_speak); иначе коротко подтверди время и заверши звонок."
    )


def apply_schedule_callback(
    call: CallRecord | None,
    campaign: CampaignConfig,
    parameters: dict[str, Any],
    tool_call_id: str,
    *,
    reference_utc: datetime | None = None,
) -> dict[str, Any]:
    callback_at = str(parameters.get("callback_at") or "").strip()
    callback_crop = str(parameters.get("callback_crop") or "").strip() or None
    reason = str(parameters.get("reason") or "").strip() or None
    if not callback_at:
        raise ValueError("Не указаны дата и время перезвона (callback_at)")

    callback_iso = resolve_callback_iso(
        callback_at,
        timezone_name=campaign.delivery.timezone,
        reference_utc=reference_utc,
    )
    if callback_iso is None:
        raise ValueError(
            "Не удалось распознать дату и время перезвона (callback_at). "
            "Уточни день и время перезвона у собеседника."
        )

    if call is not None:
        call.callback_scheduled_at = callback_at
        call.callback_scheduled_at_iso = callback_iso
        _record_callback_provenance(call, "callback_at", callback_at, tool_call_id)
        if callback_crop:
            _record_callback_provenance(call, "callback_crop", callback_crop, tool_call_id)

    return {
        "callback_at": callback_at,
        "callback_scheduled_at_iso": callback_iso,
        "callback_crop": callback_crop,
        "reason": reason,
        "agent_text": _callback_agent_text(callback_at, callback_iso, callback_crop, reason),
    }
