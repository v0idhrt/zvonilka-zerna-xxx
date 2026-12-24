from __future__ import annotations

import re
from typing import Any

from app.modules.campaigns.contracts import SchemaField

from .address_parser import (
    clean_address_stutters,
    extract_street_or_address,
    is_pure_street_turn,
    strip_trailing_street_from_region,
)
from .clauses import extract_clean_slot_answer, extract_contact_name_from_text
from .patterns import _ORG_RE
from .ru_numbers import clean_org_name, normalize_russian_number_words, parse_ru_number


def extract_generic_schema_field_from_text(field: SchemaField, text: str) -> Any:
    """Zero-Code generic extractor for any custom user-added field/column based on label, name, and type."""
    if field.type == "enum" and field.enum_values:
        low_text = text.lower().replace("ё", "е")
        for enum_val in field.enum_values:
            if enum_val.lower().replace("ё", "е") in low_text:
                return enum_val
        return None

    raw_words = re.findall(r"[а-яА-ЯёЁa-zA-Z0-9]{3,}", f"{field.label} {field.name.replace('_', ' ')}")
    keywords = [w.lower().replace("ё", "е") for w in raw_words]
    if not keywords:
        return None

    stem_alts = "|".join(re.escape(w[:5] if len(w) >= 6 else w) + r"[а-яёa-z0-9]*" for w in keywords)
    norm_text = normalize_russian_number_words(text)

    if field.type == "number":
        m = re.search(
            rf"(?:{stem_alts})[^\d\-]{{0,24}}(\d{{1,3}}(?:[\s\u00a0]\d{{3}})*(?:[.,]\d+)?|\d+(?:[.,]\d+)?)",
            norm_text.replace("ё", "е"),
            re.IGNORECASE,
        )
        if m:
            return parse_ru_number(m.group(1))
        return None

    if field.type == "boolean":
        norm = norm_text.lower().replace("ё", "е")
        if re.search(rf"(?:без|нет)\s+(?:{stem_alts})", norm) or re.search(rf"(?:{stem_alts})\s*(?:—|:|-)?\s*нет\b", norm):
            return False
        if re.search(rf"(?:есть|да|с)\s+(?:{stem_alts})", norm) or re.search(rf"(?:{stem_alts})\s*(?:—|:|-)?\s*(?:да|есть)\b", norm):
            return True
        return None

    m_str = re.search(
        rf"\b(?:{stem_alts})\s*(?:—|:|-|это|=)\s*([^\.,;\n]{{2,60}})",
        text,
        re.IGNORECASE,
    )
    if m_str:
        return m_str.group(1).strip(" «»\"'")
    m_code = re.search(rf"\b(?:{stem_alts})\s+(\d{{4,15}})\b", text, re.IGNORECASE)
    if m_code:
        return m_code.group(1)
    return None


_BUILTIN_FIELDS = frozenset({
    "supplier_name", "contact_name", "region_district", "pickup_location",
    "callback_at", "callback_crop", "lead_source", "elevator_booking_id",
})
_BUILTIN_COLUMNS = frozenset({
    "crop", "grade", "volume_tons", "protein_pct", "moisture_pct", "gluten_pct",
    "price_rub_per_ton", "price_status", "competitor_offer_rub_per_ton", "vat_mode",
    "quality", "delivery_terms", "delivery_destination",
})


def extract_custom_values(
    fields: list[SchemaField], text: str, *, columns: bool = False,
) -> dict[str, Any]:
    builtin_names = _BUILTIN_COLUMNS if columns else _BUILTIN_FIELDS
    values: dict[str, Any] = {}
    for field in fields:
        if field.name not in builtin_names:
            value = extract_generic_schema_field_from_text(field, text)
            if value is not None:
                values[field.name] = value
    return values


def extract_scalar_values(
    fields: list[SchemaField], text: str, agent_intent: str | None,
) -> dict[str, Any]:
    names = {field.name for field in fields}
    values: dict[str, Any] = {}
    if "supplier_name" in names and (org := _ORG_RE.search(text)):
        values["supplier_name"] = clean_org_name(org.group(1))
    if "contact_name" in names:
        name = extract_contact_name_from_text(text, agent_asked_name=agent_intent == "contact_name")
        if name:
            values["contact_name"] = name
    if "region_district" in names:
        district = _extract_district(text, agent_intent)
        if district:
            values["region_district"] = district
    if "pickup_location" in names:
        location = _extract_location(text, agent_intent)
        if location:
            values["pickup_location"] = location
    values.update(extract_custom_values(fields, text))
    return values


def _extract_district(text: str, agent_intent: str | None) -> str | None:
    dm = re.search(r"(?:в\s+)?([А-ЯЁа-яё\-]{3,25}(?:ском|ский|ского))\s+район[а-яё]*", text, re.IGNORECASE)
    if dm and "?" not in text:
        return f"{dm.group(1).strip()} район"
    if is_pure_street_turn(text):
        return None
    if agent_intent == "district":
        ans = extract_clean_slot_answer(text, "district")
        return strip_trailing_street_from_region(ans) if ans else None
    return None


def _extract_location(text: str, agent_intent: str | None) -> str | None:
    if street := extract_street_or_address(text):
        return street
    lm = re.search(
        r"(?:из\s+|от\s+|в\s+)?((?:станиц[аыеу]|ст\.|село|с\.|хутор|х\.|пос[её]лок|п\.|город|г\.)\s*[А-ЯЁ][а-яё\-]{2,25})",
        text,
        re.IGNORECASE,
    )
    if lm and "?" not in text:
        return clean_address_stutters(lm.group(1))
    if agent_intent == "pickup_location":
        return extract_clean_slot_answer(text, "pickup_location")
    return None
