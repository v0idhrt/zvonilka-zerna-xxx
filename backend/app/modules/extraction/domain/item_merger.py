from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from app.modules.calls.contracts import ProvenanceEntry, ToolCallLog, TranscriptTurn
from app.modules.campaigns.contracts import SchemaField

from .agro_extractor import rebuild_quality_summary
from .provenance import tool_source, transcript_source


def resolve_existing_item_index(items: list[dict[str, Any]], key_col: str, candidate_key: str) -> int | None:
    cand_norm = candidate_key.strip().lower().replace("ё", "е")
    if not cand_norm:
        return None
    for idx, it in enumerate(items):
        existing_norm = str(it.get(key_col) or "").strip().lower().replace("ё", "е")
        if existing_norm == cand_norm:
            return idx
    cand_base = cand_norm.split()[0]
    prefix_matches: list[int] = []
    for idx, it in enumerate(items):
        existing_norm = str(it.get(key_col) or "").strip().lower().replace("ё", "е")
        if existing_norm and existing_norm.split()[0] == cand_base:
            prefix_matches.append(idx)
    if len(prefix_matches) == 1:
        idx = prefix_matches[0]
        existing_val = str(items[idx].get(key_col) or "")
        if len(candidate_key) > len(existing_val):
            items[idx][key_col] = candidate_key
        return idx
    return None


class ItemMerger:
    """Rebuild the item table in transcript order and overlay confirmed live tool updates."""

    def __init__(self, column_defs: list[SchemaField], provenance: dict[str, ProvenanceEntry]) -> None:
        self.columns = list(dict.fromkeys(column.name for column in column_defs))
        self.key_column = "crop" if "crop" in self.columns or not self.columns else self.columns[0]
        self.items: list[dict[str, Any]] = []
        self.provenance = provenance
        self.focused_index: int | None = None

    def _find_target_without_key(
        self, clause_text: str, agent_crop: str | None, agent_intent: str | None,
    ) -> int | None:
        if re.search(r"перв[а-яё]*\s+позици", clause_text, re.IGNORECASE) and len(self.items) >= 1:
            return 0
        if re.search(r"втор[а-яё]*\s+позици", clause_text, re.IGNORECASE) and len(self.items) >= 2:
            return 1
        if re.search(r"треть[а-яё]*\s+позици", clause_text, re.IGNORECASE) and len(self.items) >= 3:
            return 2
        if agent_crop:
            return resolve_existing_item_index(self.items, self.key_column, agent_crop)
        if len(self.items) == 1:
            return 0
        if agent_intent is not None and self.focused_index is not None and self.focused_index < len(self.items):
            return self.focused_index
        return None

    def _new_row(self, values: dict[str, Any]) -> dict[str, Any]:
        row: dict[str, Any] = {"item_id": f"item_{len(self.items) + 1}"}
        row.update({name: deepcopy(values.get(name)) for name in self.columns})
        return row

    def merge_clause(
        self,
        key: str | None,
        fields: dict[str, Any],
        source: ProvenanceEntry,
        *,
        agent_crop: str | None,
        agent_intent: str | None,
    ) -> None:
        if key:
            index = resolve_existing_item_index(self.items, self.key_column, key)
            if index is None:
                index = len(self.items)
                self.items.append(self._new_row({self.key_column: key}))
                self.provenance[f"items[{index}].{self.key_column}"] = source
        elif fields:
            index = self._find_target_without_key(source.quote or "", agent_crop, agent_intent)
            if index is None and agent_crop:
                index = len(self.items)
                self.items.append(self._new_row({self.key_column: agent_crop}))
                self.provenance[f"items[{index}].{self.key_column}"] = source
        else:
            return
        if index is None:
            return

        self.focused_index = index
        row = self.items[index]
        if fields.get("grade") and self.key_column == "crop":
            if str(row.get("crop") or "").lower() == "пшеница":
                row["crop"] = f"Пшеница {fields['grade']}"
        self._merge_transcript_fields(index, fields, source)
        rebuild_quality_summary(row)

    def confirm_price(
        self, price: int | float, exw: bool, source: ProvenanceEntry,
    ) -> None:
        index = self.focused_index if self.focused_index is not None else (0 if len(self.items) == 1 else None)
        if index is None:
            return
        fields: dict[str, Any] = {"price_rub_per_ton": price}
        if exw:
            fields["delivery_terms"] = "Самовывоз"
            if self.items[index].get("price_status") != "Порог переговоров":
                fields["price_status"] = "Подтверждена с места"
        self._merge_transcript_fields(index, fields, source)

    def _merge_transcript_fields(
        self, index: int, fields: dict[str, Any], source: ProvenanceEntry,
    ) -> None:
        row = self.items[index]
        for name, value in fields.items():
            if name in self.columns and value is not None:
                row[name] = value
                self.provenance[f"items[{index}].{name}"] = source

    def replay_upserts(self, tool_calls: list[ToolCallLog]) -> None:
        if not self.columns:
            return
        for row, sources in self._collect_upserts(tool_calls):
            key = str(row.get(self.key_column) or "").strip()
            index = resolve_existing_item_index(self.items, self.key_column, key) if key else None
            if index is None:
                index = len(self.items)
                self.items.append(self._new_row(row))
                for name, tool_call_id in sources.items():
                    self.provenance[f"items[{index}].{name}"] = tool_source(tool_call_id)
                continue
            target = self.items[index]
            for name in self.columns:
                value = row.get(name)
                if value is not None:
                    previous = target.get(name)
                    target[name] = deepcopy(value)
                    path = f"items[{index}].{name}"
                    if previous != value or path not in self.provenance:
                        self.provenance[path] = tool_source(sources.get(name))

    def _collect_upserts(
        self, tool_calls: list[ToolCallLog],
    ) -> list[tuple[dict[str, Any], dict[str, str]]]:
        entries: list[tuple[dict[str, Any], dict[str, str]]] = []
        for tool_call in tool_calls:
            if tool_call.tool_name != "upsert_offer_item" or not tool_call.ok:
                continue
            params = tool_call.parameters or {}
            explicit_id = params.get("item_id")
            index = None
            if explicit_id:
                index = next(
                    (i for i, (row, _) in enumerate(entries) if row.get("item_id") == explicit_id), None,
                )
            key = str(params.get(self.key_column) or "").strip()
            if index is None and key:
                index = resolve_existing_item_index([row for row, _ in entries], self.key_column, key)
            if index is None:
                row = {"item_id": str(explicit_id or f"item_{len(entries) + 1}")}
                row.update(dict.fromkeys(self.columns))
                sources: dict[str, str] = {}
                entries.append((row, sources))
            else:
                row, sources = entries[index]
            for name in self.columns:
                value = params.get(name)
                if value is not None and value != "":
                    row[name] = value
                    sources[name] = tool_call.tool_call_id
        return entries

    def apply_llm_fallback(self, data: dict[str, Any] | None, transcript: list[TranscriptTurn]) -> None:
        if self.items or not data or not isinstance(data.get("items"), list):
            return
        first_user_turn = next((turn for turn in transcript if turn.role == "user"), None)
        for raw_item in data["items"]:
            if not isinstance(raw_item, dict):
                continue
            index = len(self.items)
            row = self._new_row(raw_item)
            self.items.append(row)
            if first_user_turn:
                source = transcript_source(first_user_turn.text, first_user_turn.timestamp_sec)
                for name in self.columns:
                    if row[name] is not None:
                        self.provenance[f"items[{index}].{name}"] = source

    def finish(self) -> list[dict[str, Any]]:
        for index, item in enumerate(self.items, start=1):
            item["item_id"] = f"item_{index}"
        return self.items
