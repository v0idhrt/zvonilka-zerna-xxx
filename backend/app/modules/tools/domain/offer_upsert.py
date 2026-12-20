from __future__ import annotations

import hashlib
import json
from typing import Any

from app.modules.calls.public import CallRecord, ProvenanceEntry
from app.modules.campaigns.public import CampaignConfig


def compute_idempotency_key(
    attempt_id: str | None,
    tool_name: str,
    parameters: dict[str, Any],
    explicit_key: str | None,
) -> str:
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    canonical = json.dumps(parameters, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:10]
    prefix = attempt_id or "anon"
    return f"idem_{prefix}_{tool_name}_{digest}"


def _primary_item_key_column(campaign: CampaignConfig) -> str:
    table = campaign.schema_config.items_table
    if table and table.columns:
        for col in table.columns:
            if col.name == "crop":
                return "crop"
        for col in table.columns:
            if col.required and col.type == "string":
                return col.name
        return table.columns[0].name
    return "crop"


def _normalize_item_key(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().replace("ё", "е").split())


def _find_target_index(
    items: list[dict[str, Any]],
    parameters: dict[str, Any],
    key_col: str,
) -> int | None:
    explicit_item_id = parameters.get("item_id")
    if explicit_item_id:
        for idx, existing in enumerate(items):
            if existing.get("item_id") == explicit_item_id:
                return idx
    incoming_key_norm = _normalize_item_key(parameters.get(key_col))
    if incoming_key_norm:
        for idx, existing in enumerate(items):
            if _normalize_item_key(existing.get(key_col)) == incoming_key_norm:
                return idx
    return None


def _upsert_item(
    items_list: list[dict[str, Any]],
    parameters: dict[str, Any],
    col_names: list[str],
    key_col: str,
) -> tuple[dict[str, Any], int, str]:
    target_idx = _find_target_index(items_list, parameters, key_col)
    if target_idx is not None:
        item = dict(items_list[target_idx])
        for col in col_names:
            if col in parameters and parameters[col] is not None and parameters[col] != "":
                item[col] = parameters[col]
        items_list[target_idx] = item
        return item, target_idx, "updated"

    explicit_item_id = parameters.get("item_id")
    new_id = str(explicit_item_id) if explicit_item_id else f"item_{len(items_list) + 1}"
    item: dict[str, Any] = {"item_id": new_id}
    for col in col_names:
        val = parameters.get(col)
        item[col] = val if (val is not None and val != "") else None
    items_list.append(item)
    return item, len(items_list) - 1, "created"


def _record_provenance(
    call: CallRecord,
    parameters: dict[str, Any],
    col_names: list[str],
    row_index: int,
    tool_call_id: str,
) -> None:
    for col in col_names:
        if col in parameters and parameters[col] is not None and parameters[col] != "":
            call.provenance[f"items[{row_index}].{col}"] = ProvenanceEntry(
                source_type="tool_call",
                quote=None,
                timestamp_sec=None,
                tool_call_id=tool_call_id,
            )


def apply_upsert_offer_item(
    call: CallRecord | None,
    campaign: CampaignConfig,
    parameters: dict[str, Any],
    tool_call_id: str,
) -> dict[str, Any]:
    table = campaign.schema_config.items_table
    col_names = [c.name for c in table.columns] if table and table.columns else list(parameters.keys())
    key_col = _primary_item_key_column(campaign)
    items_list: list[dict[str, Any]] = list(call.items) if call is not None else []
    item, row_index, action_taken = _upsert_item(items_list, parameters, col_names, key_col)
    if call is not None:
        call.items = items_list
        _record_provenance(call, parameters, col_names, row_index, tool_call_id)
    summary_parts = [f"{k}={v}" for k, v in item.items() if v is not None]
    agent_text = (
        f"Позиция {item['item_id']} ({action_taken}): "
        + ", ".join(summary_parts)
        + f". Всего позиций в карточке: {len(items_list)}."
    )
    return {
        "action": action_taken,
        "item": item,
        "total_items": len(items_list),
        "agent_text": agent_text,
    }
