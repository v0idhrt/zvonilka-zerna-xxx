from __future__ import annotations

import re
from typing import Any

from app.modules.campaigns.contracts import CampaignConfig, FunnelCondition, FunnelRule


def evaluate_single_rule(
    rule: FunnelRule,
    campaign: CampaignConfig,
    extracted_fields: dict[str, Any],
    items: list[dict[str, Any]],
    user_full_text: str,
    technical: str = "answered",
) -> bool:
    if rule.conditions is not None:
        if technical != "answered" and not any(c.field == "technical" for c in rule.conditions):
            return False
        join = any if rule.join == "OR" else all
        return not rule.conditions or join(
            _matches_condition(condition, campaign, extracted_fields, items, user_full_text, technical)
            for condition in rule.conditions
        )
    return _matches_expression(rule.condition.strip(), campaign, extracted_fields, items, user_full_text)


def _compare(condition: FunnelCondition, value: Any) -> bool:
    actual = str(value if value is not None else "").lower()
    expected = condition.value.lower()
    if condition.op == "заполнено":
        return bool(actual)
    if condition.op == "пусто":
        return not actual
    if condition.op == "содержит":
        return expected in actual
    if condition.op == "≠":
        return actual != expected
    if condition.op in {">", "<"}:
        try:
            left, right = float(actual.replace(",", ".")), float(expected.replace(",", "."))
        except ValueError:
            return False
        return left > right if condition.op == ">" else left < right
    return actual == expected


def _matches_condition(
    condition: FunnelCondition,
    campaign: CampaignConfig,
    extracted_fields: dict[str, Any],
    items: list[dict[str, Any]],
    user_full_text: str,
    technical: str,
) -> bool:
    name = condition.field
    table = campaign.schema_config.items_table
    if table and any(col.name == name for col in table.columns):
        check = all if condition.mode == "Все" else any
        return bool(items) and check(_compare(condition, item.get(name)) for item in items)
    special = {"intent": user_full_text, "technical": technical, "refusal": "active"}
    return _compare(condition, special.get(name, extracted_fields.get(name)))


def _matches_expression(
    cond: str,
    campaign: CampaignConfig,
    extracted_fields: dict[str, Any],
    items: list[dict[str, Any]],
    user_full_text: str,
) -> bool:
    if not cond:
        return False

    if cond == "any_item_missing_required":
        if not items or not campaign.schema_config.items_table:
            return False
        req_cols = [c.name for c in campaign.schema_config.items_table.columns if c.required]
        for it in items:
            for col_name in req_cols:
                if it.get(col_name) in (None, ""):
                    return True
        return False

    if cond == "any_field_missing_required":
        req_fields = [f.name for f in campaign.schema_config.fields if f.required]
        return any(extracted_fields.get(fn) in (None, "") for fn in req_fields)

    if cond.startswith("field_missing:"):
        fname = cond.split(":", 1)[1].strip()
        return extracted_fields.get(fname) in (None, "")

    if cond.startswith("field_present:"):
        fname = cond.split(":", 1)[1].strip()
        return extracted_fields.get(fname) not in (None, "")

    if cond.startswith("field_equals:"):
        expr = cond.split(":", 1)[1].strip()
        if "=" in expr:
            fname, expected = expr.split("=", 1)
            actual = extracted_fields.get(fname.strip())
            return actual is not None and str(actual).strip().lower() == expected.strip().lower()

    if cond.startswith("item_field_missing:"):
        cname = cond.split(":", 1)[1].strip()
        return bool(items) and any(it.get(cname) in (None, "") for it in items)

    if cond.startswith("item_field_equals:"):
        expr = cond.split(":", 1)[1].strip()
        if "=" in expr:
            cname, expected = expr.split("=", 1)
            return bool(items) and any(
                it.get(cname.strip()) is not None
                and str(it.get(cname.strip())).strip().lower() == expected.strip().lower()
                for it in items
            )

    if cond.startswith(("item_number_gt:", "item_number_gte:", "item_number_lt:")):
        return _matches_item_number(cond, items)

    if cond.startswith("items_count_gte:"):
        try:
            n = int(cond.split(":", 1)[1].strip())
            return len(items) >= n
        except ValueError:
            return False

    if cond.startswith("transcript_contains:"):
        kw = cond.split(":", 1)[1].strip().lower().replace("ё", "е")
        return bool(kw) and kw in user_full_text.lower().replace("ё", "е")

    return False


def _matches_item_number(cond: str, items: list[dict[str, Any]]) -> bool:
    op_kind, expr = cond.split(":", 1)
    match = re.match(r"([a-zA-Z0-9_]+)\s*(?:>=|>|<|=)?\s*([0-9.,]+)", expr.strip())
    if not match or not items:
        return False
    name = match.group(1)
    threshold = float(match.group(2).replace(",", "."))
    for item in items:
        value = item.get(name)
        if isinstance(value, (int, float)):
            if op_kind == "item_number_gt" and value > threshold:
                return True
            if op_kind == "item_number_gte" and value >= threshold:
                return True
            if op_kind == "item_number_lt" and value < threshold:
                return True
    return False
