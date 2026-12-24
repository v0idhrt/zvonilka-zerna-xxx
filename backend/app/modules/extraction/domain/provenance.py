from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.modules.calls.contracts import CallRecord, ProvenanceEntry, TranscriptTurn
from app.modules.campaigns.contracts import SchemaField

from .callbacks import detect_callback_signals


def transcript_source(quote: str, timestamp_sec: float) -> ProvenanceEntry:
    return ProvenanceEntry(source_type="transcript_quote", quote=quote, timestamp_sec=timestamp_sec)


def tool_source(tool_call_id: str | None) -> ProvenanceEntry:
    return ProvenanceEntry(source_type="tool_call", tool_call_id=tool_call_id)


def initialize_scalar_fields(
    fields: list[SchemaField], call: CallRecord,
) -> tuple[dict[str, Any], dict[str, ProvenanceEntry]]:
    values: dict[str, Any] = {}
    provenance: dict[str, ProvenanceEntry] = {}
    for field in fields:
        path = f"extracted_fields.{field.name}"
        previous = call.provenance.get(path)
        if previous is not None and previous.source_type == "transcript_quote":
            values[field.name] = None
        else:
            values[field.name] = deepcopy(call.extracted_fields.get(field.name))
            if previous is not None:
                provenance[path] = previous.model_copy()

    for tool_call in call.tool_calls:
        result = tool_call.result
        if not tool_call.ok or not isinstance(result, dict):
            continue
        for field in fields:
            name = field.name
            path = f"extracted_fields.{name}"
            if "booking_id" in result and (name == "elevator_booking_id" or name.endswith("booking_id")):
                values[name] = str(result["booking_id"])
                provenance[path] = tool_source(tool_call.tool_call_id)
            if name in result and result[name] is not None:
                values[name] = deepcopy(result[name])
                provenance[path] = tool_source(tool_call.tool_call_id)
    return values, provenance


def _coerce_llm_scalar(field: SchemaField, raw_value: Any) -> Any:
    if isinstance(raw_value, str):
        raw_value = raw_value.strip()
        if not raw_value:
            return None
    elif raw_value is None or isinstance(raw_value, (dict, list)):
        return None
    if field.type == "enum":
        allowed = field.enum_values or []
        for allowed_val in allowed:
            if isinstance(raw_value, str) and allowed_val.lower() == raw_value.lower():
                return allowed_val
        return None
    if field.type == "number":
        if isinstance(raw_value, bool):
            return None
        if isinstance(raw_value, (int, float)):
            return raw_value
        try:
            number = float(str(raw_value).replace(",", "."))
        except ValueError:
            return None
        return int(number) if number.is_integer() else number
    if field.type == "boolean":
        return raw_value if isinstance(raw_value, bool) else None
    if field.type == "string" and not isinstance(raw_value, str):
        return str(raw_value)
    return raw_value


def _llm_source_turn(user_turns: list[TranscriptTurn], value: Any) -> TranscriptTurn | None:
    if not user_turns:
        return None
    if isinstance(value, str) and value.strip():
        needle = value.strip().lower()
        for turn in reversed(user_turns):
            if needle in turn.text.lower():
                return turn
    return user_turns[-1]


def apply_llm_scalar_fallback(
    schema_fields: list[SchemaField],
    fields: dict[str, Any],
    provenance: dict[str, ProvenanceEntry],
    data: dict[str, Any] | None,
    transcript: list[TranscriptTurn],
) -> None:
    """Fills only still-empty scalar fields from Post-Call LLM output with transcript provenance."""
    if not data or not isinstance(data.get("extracted_fields"), dict):
        return
    raw_fields = data["extracted_fields"]
    user_turns = [turn for turn in transcript if turn.role == "user" and turn.text.strip()]
    inbound_promise = detect_callback_signals(user_turns).inbound_promise
    for field in schema_fields:
        name = field.name
        if name not in fields or fields.get(name) is not None:
            continue
        if name == "callback_at" and inbound_promise:
            continue
        value = _coerce_llm_scalar(field, raw_fields.get(name))
        if value is None:
            continue
        fields[name] = value
        source_turn = _llm_source_turn(user_turns, raw_fields.get(name))
        if source_turn is not None:
            provenance[f"extracted_fields.{name}"] = transcript_source(
                source_turn.text, source_turn.timestamp_sec,
            )
