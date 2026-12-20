from __future__ import annotations

import csv
import io
from typing import Any

from app.modules.calls.public import CallRecord, RefusalRecord
from app.modules.campaigns.public import CampaignConfig

_BASE_COLUMNS = [
    "attempt_id",
    "campaign_id",
    "created_at",
    "phone",
    "tech_status",
    "funnel_stage",
    "next_action",
    "refusal_status",
    "callback_scheduled_at",
    "callback_scheduled_at_iso",
    "recording_url",
]


def _collect_offer_columns(
    calls: list[CallRecord],
    campaigns: list[CampaignConfig],
    campaign_id: str | None,
) -> tuple[list[str], list[str], list[str]]:
    campaigns_map = {c.id: c for c in campaigns}
    scalar_keys: list[str] = []
    item_keys: list[str] = []

    if campaign_id and campaign_id in campaigns_map:
        camp = campaigns_map[campaign_id]
        scalar_keys = [f.name for f in camp.schema_config.fields]
        if camp.schema_config.items_table:
            item_keys = [col.name for col in camp.schema_config.items_table.columns]
    else:
        for camp in campaigns_map.values():
            for f in camp.schema_config.fields:
                if f.name not in scalar_keys:
                    scalar_keys.append(f.name)
            if camp.schema_config.items_table:
                for col in camp.schema_config.items_table.columns:
                    if col.name not in item_keys:
                        item_keys.append(col.name)

    for c in calls:
        for k in c.extracted_fields:
            if k not in scalar_keys:
                scalar_keys.append(k)
        for it in c.items:
            for k in it:
                if k != "item_id" and k not in item_keys:
                    item_keys.append(k)

    all_cols = (
        _BASE_COLUMNS
        + [k for k in scalar_keys if k not in _BASE_COLUMNS]
        + ["item_id"]
        + [
            k
            for k in item_keys
            if k not in _BASE_COLUMNS and k not in scalar_keys and k != "item_id"
        ]
    )
    return all_cols, scalar_keys, item_keys


def build_flat_offer_rows(
    calls: list[CallRecord],
    campaigns: list[CampaignConfig],
    campaign_id: str | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    all_cols, scalar_keys, item_keys = _collect_offer_columns(calls, campaigns, campaign_id)
    rows: list[dict[str, Any]] = []

    for c in calls:
        base_row: dict[str, Any] = {
            "attempt_id": c.attempt_id,
            "campaign_id": c.campaign_id,
            "created_at": c.created_at,
            "phone": c.phone,
            "tech_status": c.axes.tech_status,
            "funnel_stage": c.axes.funnel_stage,
            "next_action": c.axes.next_action,
            "refusal_status": c.axes.refusal_status,
            "callback_scheduled_at": c.callback_scheduled_at,
            "callback_scheduled_at_iso": c.callback_scheduled_at_iso,
            "recording_url": c.recording_url,
        }
        for sk in scalar_keys:
            base_row[sk] = c.extracted_fields.get(sk)

        if c.items:
            for it in c.items:
                row = dict(base_row)
                row["item_id"] = it.get("item_id")
                for ik in item_keys:
                    row[ik] = it.get(ik)
                rows.append(row)
        else:
            row = dict(base_row)
            row["item_id"] = None
            for ik in item_keys:
                row[ik] = None
            rows.append(row)

    return all_cols, rows


def rows_to_csv_bytes(columns: list[str], rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in columns})
    # UTF-8 BOM for clean Cyrillic display in Microsoft Excel
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _build_funnel_card(call: CallRecord) -> dict[str, Any]:
    return {
        "attempt_id": call.attempt_id,
        "campaign_id": call.campaign_id,
        "phone": call.phone,
        "supplier_name": call.extracted_fields.get("supplier_name"),
        "contact_name": call.extracted_fields.get("contact_name"),
        "axes": call.axes.model_dump(),
        "items_count": len(call.items),
        "items": call.items,
        "callback_scheduled_at": call.callback_scheduled_at,
        "callback_scheduled_at_iso": call.callback_scheduled_at_iso,
        "recording_url": call.recording_url,
        "created_at": call.created_at,
    }


def build_funnel_summary(
    calls: list[CallRecord],
    campaigns: list[CampaignConfig],
    refusals: list[RefusalRecord],
    campaign_id: str | None = None,
) -> dict[str, Any]:
    target_camp = next(
        (c for c in campaigns if c.id == campaign_id),
        campaigns[0] if campaigns else None,
    )
    stage_order: list[str] = list(target_camp.funnel_rules.stages) if target_camp else []
    if "Ожидание дозвона" not in stage_order:
        stage_order.insert(0, "Ожидание дозвона")

    kanban: dict[str, list[dict[str, Any]]] = {s: [] for s in stage_order}
    for c in calls:
        st = c.axes.funnel_stage or "Ожидание дозвона"
        kanban.setdefault(st, []).append(_build_funnel_card(c))

    columns, flat_rows = build_flat_offer_rows(calls, campaigns, campaign_id=campaign_id)
    return {
        "campaign_id": campaign_id,
        "total_calls": len(calls),
        "total_offers": sum(len(c.items) for c in calls),
        "total_refusals": len(refusals),
        "stages": [
            {"stage": stage_name, "count": len(cards), "cards": cards}
            for stage_name, cards in kanban.items()
        ],
        "table_columns": columns,
        "table_rows": flat_rows,
    }
