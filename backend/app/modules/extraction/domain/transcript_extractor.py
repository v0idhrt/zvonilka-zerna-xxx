from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.modules.calls.contracts import ProvenanceEntry, TranscriptTurn
from app.modules.campaigns.contracts import SchemaConfig

from .address_parser import extract_standalone_house_number, merge_house_number_into_address
from .agro_extractor import extract_agro_clause_fields
from .callbacks import extract_callback_text, is_inbound_callback
from .clauses import (
    detect_agent_question_intent,
    find_crop_mentions,
    is_negated_crop_clause,
    slice_turn_into_item_clauses,
)
from .generic_extractor import extract_custom_values, extract_generic_schema_field_from_text, extract_scalar_values
from .item_merger import ItemMerger
from .provenance import transcript_source
from .ru_numbers import normalize_russian_number_words, parse_ru_number, strip_negated_corrections


@dataclass
class _AgentContext:
    crop: str | None = None
    intent: str | None = None
    proposed_price: int | float | None = None
    mentioned_exw: bool = False

    def observe(self, text: str) -> None:
        mentions = find_crop_mentions(text)
        if len(mentions) == 1:
            self.crop = mentions[0][2]
        self.intent, self.proposed_price = detect_agent_question_intent(text)
        self.mentioned_exw = bool(
            re.search(r"с\s+места|сами\s+вывезем|сами\s+забер[её]м|со\s+склада|самовывоз", text, re.IGNORECASE)
        )


@dataclass
class TranscriptContext:
    callback_crop: str | None
    agent_crop: str | None


def extract_transcript(
    schema: SchemaConfig,
    transcript: list[TranscriptTurn],
    fields: dict[str, Any],
    provenance: dict[str, ProvenanceEntry],
    items: ItemMerger,
) -> TranscriptContext:
    agent = _AgentContext()
    callback_crops: list[str] = []
    for turn in transcript:
        text = turn.text.strip()
        if not text:
            continue
        if turn.role == "agent":
            agent.observe(text)
        elif turn.role == "user":
            ts = float(turn.timestamp_sec or 0.0)
            source = transcript_source(text, ts)
            _merge_scalar_turn(schema, fields, provenance, source, text, agent.intent)
            if schema.items_table and items.columns:
                _extract_items_from_turn(schema, items, agent, text, ts, callback_crops)
    return TranscriptContext(callback_crops[0] if callback_crops else None, agent.crop)


def _merge_scalar_turn(
    schema: SchemaConfig,
    fields: dict[str, Any],
    provenance: dict[str, ProvenanceEntry],
    source: ProvenanceEntry,
    text: str,
    intent: str | None,
) -> None:
    values = extract_scalar_values(schema.fields, text, intent)
    if (
        "pickup_location" in fields
        and "pickup_location" not in values
        and intent in {None, "district", "pickup_location"}
        and (house_num := extract_standalone_house_number(text))
    ):
        merged_addr = merge_house_number_into_address(fields.get("pickup_location"), house_num)
        if merged_addr:
            values["pickup_location"] = merged_addr
    if "callback_at" in fields:
        cb_prov = provenance.get("extracted_fields.callback_at")
        has_tool_cb = cb_prov is not None and cb_prov.source_type == "tool_call"
        if is_inbound_callback(text):
            fields["callback_at"] = None
            provenance.pop("extracted_fields.callback_at", None)
        elif not has_tool_cb and (callback := extract_callback_text(text, intent)):
            values["callback_at"] = callback
    for name, value in values.items():
        fields[name] = value
        provenance[f"extracted_fields.{name}"] = source


def _extract_items_from_turn(
    schema: SchemaConfig,
    items: ItemMerger,
    agent: _AgentContext,
    text: str,
    timestamp_sec: float,
    callback_crops: list[str],
) -> None:
    if schema.items_table is None:
        return
    columns = schema.items_table.columns
    key_def = next((column for column in columns if column.name == items.key_column), None)
    if agent.proposed_price is not None and _confirms_price(text, agent):
        items.confirm_price(agent.proposed_price, agent.mentioned_exw, transcript_source(text, timestamp_sec))
    for crop_name, clause in slice_turn_into_item_clauses(text):
        if crop_name:
            callback_crops.append(crop_name)
            if is_negated_crop_clause(clause) or _is_crop_question(text, clause):
                continue

        values = extract_agro_clause_fields(clause, agent_intent=agent.intent)
        _apply_price_gap(items, agent.intent, clause, values)
        # An explicit crop + correction marker can supply a price without repeating the units.
        if crop_name and "price_rub_per_ton" not in values and agent.intent not in {"competitor_offer", "price_gap"}:
            corrected_price = _bare_corrected_price(clause)
            if corrected_price is not None:
                values["price_rub_per_ton"] = corrected_price
        values.update(extract_custom_values(columns, clause, columns=True))

        key = crop_name
        if key is None and items.key_column != "crop" and key_def:
            key_value = values.get(key_def.name)
            if key_value is None:
                key_value = extract_generic_schema_field_from_text(key_def, clause)
            if key_value is not None:
                key = str(key_value)
        items.merge_clause(
            key, values, transcript_source(clause, timestamp_sec),
            agent_crop=agent.crop, agent_intent=agent.intent,
        )


def _confirms_price(text: str, agent: _AgentContext) -> bool:
    return bool(
        agent.intent == "price_confirm"
        and re.search(r"\b(?:да|верно|точно|ага|угу|готов[ы]?)\b", text, re.IGNORECASE)
        and not re.search(
            r"\b(?:нет|не\s+(?:готов\w*|соглас\w*|устраива\w*|отдам|отдадим|продам|продадим|пойд[её]т))\b",
            text,
            re.IGNORECASE,
        )
    )


def _is_crop_question(text: str, clause: str) -> bool:
    return bool(
        "?" in text
        and re.search(r"\bвы\b.*\b(?:покупает|бер[её]т|закупает|принимает)", clause, re.IGNORECASE)
        and not re.search(r"\b(?:у\s+нас|есть|тонн)\b", clause, re.IGNORECASE)
    )


def _apply_price_gap(
    items: ItemMerger, agent_intent: str | None, clause: str, values: dict[str, Any],
) -> None:
    if agent_intent != "price_gap" or "price_rub_per_ton" in values or items.focused_index is None:
        return
    norm_gap = normalize_russian_number_words(clause)
    gap_kg = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:руб[а-яё.]*\s*)?(?:за\s+кило|за\s+кг)", norm_gap, re.IGNORECASE)
    comp_offer = items.items[items.focused_index].get("competitor_offer_rub_per_ton")
    if gap_kg and isinstance(comp_offer, (int, float)):
        gap_val = parse_ru_number(gap_kg.group(1))
        if gap_val is not None:
            values["price_rub_per_ton"] = int(round(comp_offer + gap_val * 1000))
            values["price_status"] = "Подтверждена с места"


def _bare_corrected_price(clause: str) -> int | float | None:
    clean = strip_negated_corrections(normalize_russian_number_words(clause))
    match = re.search(r"\bвс[её]\s+же\s+(\d{1,2}[\s\u00a0]\d{3})\s*[.!]?$", clean, re.IGNORECASE)
    if match:
        value = parse_ru_number(match.group(1))
        if value is not None and 5000 <= value <= 90000:
            return value
    return None
