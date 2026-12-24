from __future__ import annotations

import re
from datetime import datetime

from app.modules.calls.public import CallRecord, RefusalRecord, ToolCallLog
from app.modules.workspace.domain.constants import ALIASES, Row, normalize_label
from app.modules.workspace.domain.primitives import (
    local_time,
    parse_datetime,
    phone_key,
    stable_id,
    to_json,
    upsert_row,
)


def project_contact(
    rows: dict[str, dict[str, Row]], by_phone: dict[str, Row], phone: str, now: str,
    *, name: str = "", supplier: str = "", region: str = "",
) -> Row:
    normalized = phone_key(phone)
    existing = by_phone.get(normalized, {})
    contact = upsert_row(
        rows["contacts"], existing.get("id") or stable_id("contact", normalized),
        phone=normalized, name=name or supplier or existing.get("name") or normalized,
        consent=existing.get("consent", "Да"), status=existing.get("status", "Доступен"),
        created=existing.get("created") or now, updated=now, company=existing.get("company", ""),
    )
    if supplier:
        matching = next(
            (company for company in rows["companies"].values()
             if company.get("name", "").strip().casefold() == supplier.strip().casefold()),
            {},
        )
        company = upsert_row(
            rows["companies"], matching.get("id") or stable_id("company", supplier.strip().casefold()),
            name=supplier, region=region or matching.get("region", ""),
            created=matching.get("created") or now, updated=now, status=matching.get("status", "Активно"),
            inn=matching.get("inn", ""), district=matching.get("district", ""), owner=matching.get("owner", ""),
        )
        contact["company"] = company["id"]
    by_phone[normalized] = contact
    return contact


def build_transcript_path(call: CallRecord) -> tuple[list[Row], dict[int, float]]:
    path: list[Row] = []
    user_times: dict[int, float] = {}
    for turn in call.transcript:
        if turn.role == "system":
            continue
        if turn.role == "user" and path and path[-1]["question"] and len(path) - 1 not in user_times:
            path[-1]["answer"] = turn.text
        else:
            path.append({
                "node": f"turn_{len(path)}", "time": int(turn.timestamp_sec),
                "question": turn.text if turn.role == "agent" else "",
                "answer": turn.text if turn.role == "user" else "",
            })
        if turn.role == "user":
            user_times[len(path) - 1] = turn.timestamp_sec
    return path, user_times


def project_tool_log(log: ToolCallLog, created: datetime, tool_ids: dict[str, str]) -> Row:
    return {
        "tool_call_id": log.tool_call_id,
        "time": max(0, int((parse_datetime(log.timestamp) - created).total_seconds())),
        "parameters": to_json(log.parameters), "tool": tool_ids.get(log.tool_name, log.tool_name),
        "status": log.http_status, "ms": log.latency_ms, "response": to_json(log.result),
        **({"key": log.idempotency_key} if log.idempotency_key else {}),
    }


def _value_key(field: Row, values: Row) -> str | None:
    keys = [field["id"], field["name"]]
    for key in keys:
        if key in values:
            return key
    labels = set(map(normalize_label, keys))
    for group in ALIASES:
        if labels & group:
            labels.update(group)
    return next((key for key in values if normalize_label(key) in labels), None)


def contains_fact(text: str, quote: str) -> bool:
    if re.fullmatch(r"[0-9]+", quote.strip()):
        return quote.strip() in re.findall(r"[0-9]+", text)
    return bool(quote.strip()) and quote in text


def _matching_quote(text: str, quote: str) -> str:
    if contains_fact(text, quote):
        return quote
    if not quote.strip():
        return ""
    match = re.search(re.escape(quote.strip()), text, re.IGNORECASE)
    return match[0] if match and contains_fact(text, match[0]) else ""


def _resolve_field_source(
    call: CallRecord, path: list[Row], user_times: dict[int, float],
    tool_indexes: dict[str, int], prov_keys: tuple[str, ...], value_text: str,
) -> Row | None:
    prov = next((call.provenance[k] for k in prov_keys if k in call.provenance), None)
    if prov and prov.tool_call_id in tool_indexes:
        quote = prov.quote or value_text
        if quote.strip():
            return {"source": f"api-{tool_indexes[prov.tool_call_id]}", "quote": quote}
    indexes = list(user_times)
    if prov and prov.timestamp_sec is not None:
        indexes.sort(key=lambda i: abs(user_times[i] - prov.timestamp_sec))
    for candidate in (prov.quote if prov else "", value_text):
        if not candidate:
            continue
        found = next(
            ((i, quote) for i in indexes if (quote := _matching_quote(path[i]["answer"], candidate))), None,
        )
        if found:
            return {"source": str(found[0]), "quote": found[1]}
    return None


def _extract_schema_values(
    call: CallRecord, schema: list[Row], raw: Row, prefix: str, path: list[Row],
    user_times: dict[int, float], tool_indexes: dict[str, int], sources: dict[str, Row], item_id: str = "",
) -> Row:
    values: Row = {}
    for field in schema:
        key = _value_key(field, raw)
        if key is None:
            continue
        field_id = field["id"]
        value = raw[key]
        if value is not None and not isinstance(value, (str, bool, int, float)):
            value = to_json(value)
        values[field_id] = value
        source = _resolve_field_source(
            call, path, user_times, tool_indexes,
            (f"{prefix}.{key}", f"{prefix}.{field_id}", item_id + field_id),
            "" if value is None else str(value),
        )
        if source is not None:
            sources[item_id + field_id] = source
    return values


def build_record_data(call: CallRecord, c: Row, path: list[Row], user_times: dict[int, float]) -> Row:
    sources: dict[str, Row] = {}
    tool_indexes = {log.tool_call_id: i for i, log in enumerate(call.tool_calls)}
    values = _extract_schema_values(
        call, c["schema"]["fields"], call.extracted_fields, "extracted_fields", path, user_times, tool_indexes, sources,
    )
    groups = c["schema"]["groups"]
    items: list[Row] = []
    if groups:
        for i, item in enumerate(call.items):
            group = next((g for g in groups if g["id"] == item.get("group")), groups[0])
            item_id = str(item.get("item_id") or f"item_{i + 1}")
            items.append({
                "item_id": item_id, "group": group["id"],
                "values": _extract_schema_values(
                    call, group["fields"], item, f"items[{i}]", path, user_times, tool_indexes, sources, item_id,
                ),
            })
    return {"values": values, "items": items, "sources": sources}


def resolve_call_status(call: CallRecord, live: bool) -> str:
    if live:
        return "Разговор" if call.axes.tech_status == "answered" else "Соединение"
    axes = call.axes
    if axes.refusal_status != "active":
        return "Отказ"
    if axes.tech_status != "answered":
        return {"busy": "Занято", "failed": "Ошибка связи", "rejected": "Автоответчик"}.get(axes.tech_status, "Недозвон")
    if axes.next_action in {"schedule_date", "callback_evening"}:
        return "Перезвонить позже"
    if axes.next_action == "manager_review":
        return "Переведён на менеджера"
    return "Успешный разговор"


def project_call(
    call: CallRecord, version: Row, contact: Row,
    calls: dict[str, Row], attempts: dict[str, Row], results: dict[str, Row],
) -> bool:
    c = version["config"]
    axes = call.axes
    mobile = c.get("profile") == "asterisk_mobile"
    live = not call.completed_at and (
        axes.tech_status in {"dialing", "ringing"} or (mobile and axes.tech_status == "answered")
    )
    sequence = re.search(r"_t(\d+)(?:_\d+)?$", call.attempt_id) if mobile else None
    attempt = int(sequence[1]) if sequence else 1
    stage = next((f["id"] for f in c["funnel"] if axes.funnel_stage in {f["name"], f["id"]}), "")
    created_dt = parse_datetime(call.created_at)
    duration = max((int(turn.timestamp_sec) for turn in call.transcript), default=0)
    if call.completed_at:
        duration = max(1, duration or int((parse_datetime(call.completed_at) - created_dt).total_seconds()))
    created = local_time(call.created_at, c["zone"])
    updated = local_time(call.completed_at or call.created_at, c["zone"])
    recording = f"/api/calls/{call.attempt_id}/audio" if call.elevenlabs_conversation_id else call.recording_url or ""
    upsert_row(
        calls, call.attempt_id, name=contact["name"], contact=contact["id"], company=contact["company"],
        campaign=call.campaign_id, agent=c["agent"], version=version["id"], created=created, updated=updated,
        startedAt=call.created_at,
        stage=stage, business=stage, next=axes.next_action, decision=axes.refusal_status,
        status=resolve_call_status(call, live), live="1" if live else "", duration=str(duration),
        recordingUrl=recording, reason=call.refusal_reason or "",
    )
    path, user_times = build_transcript_path(call)
    tool_ids = {t["backendName"]: t["id"] for t in version["tools"]}
    data = build_record_data(call, c, path, user_times)
    attempts[call.attempt_id] = {
        **data, "version": version["id"], "technical": axes.tech_status, "post": "pending" if live else "done",
        "attempt": attempt, "type": "Повтор" if attempt > 1 else "Первичный", "path": path,
        "tools": [project_tool_log(log, created_dt, tool_ids) for log in call.tool_calls],
        "intent": " ".join(step["answer"] for step in path if step["answer"]),
    }
    if not live and (axes.tech_status == "answered" or call.extracted_fields or call.items):
        old = results.get(call.attempt_id, {})
        results[call.attempt_id] = {
            **data, "id": old.get("id") or f"result-{call.attempt_id}", "call": call.attempt_id,
            "campaign": call.campaign_id, "contact": contact["id"], "stage": stage,
            "next": axes.next_action, "decision": axes.refusal_status,
            "history": old.get("history", []), "errors": old.get("errors", []),
        }
    return live


def extract_refusal_quote(refusal: RefusalRecord, call: CallRecord | None) -> str:
    turns = refusal.transcript or (call.transcript if call else [])
    return next(
        (turn.text for turn in reversed(turns)
         if turn.role == "user" and contains_fact(refusal.refusal_reason, turn.text)),
        next((turn.text for turn in reversed(turns) if turn.role == "user"), ""),
    )
