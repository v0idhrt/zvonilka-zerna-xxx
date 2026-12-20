from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.modules.calls.contracts import CallRecord, ProvenanceEntry
from app.modules.campaigns.contracts import SchemaField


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
