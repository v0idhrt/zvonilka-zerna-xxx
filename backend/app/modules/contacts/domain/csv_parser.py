from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from uuid import uuid4

from app.kernel.outcomes import CallAxes
from app.modules.contacts.contracts import ContactRecord, CSVImportResponse
from app.modules.speech.public import normalize_phone_e164

_PHONE_HEADERS = {"phone", "телефон", "номер", "tel", "mobile", "phone_number", "номер телефона"}
_SUPPLIER_HEADERS = {
    "supplier_name",
    "supplier",
    "company",
    "предприятие",
    "компания",
    "организация",
    "хозяйство",
    "название",
    "name",
}
_CONTACT_HEADERS = {"contact_name", "contact", "контакт", "контактное лицо", "фио", "лпр"}
_REGION_HEADERS = {"region", "регион", "область", "край", "район"}
_LEAD_SOURCE_HEADERS = {"lead_source", "source", "источник", "источник номера", "база"}
_SUPPLIER_STRESS_HEADERS = {"supplier_name_stress", "stress", "ударение", "произношение"}
_NOTES_HEADERS = {"notes", "comment", "комментарий", "примечание"}


@dataclass(frozen=True)
class _ColumnIndices:
    phone_idx: int
    supplier_idx: int | None
    contact_idx: int | None
    region_idx: int | None
    lead_source_idx: int | None
    supplier_stress_idx: int | None
    notes_idx: int | None
    has_header: bool


def _detect_delimiter(sample_line: str) -> str:
    if sample_line.count(";") > sample_line.count(","):
        return ";"
    if sample_line.count("\t") > max(sample_line.count(","), sample_line.count(";")):
        return "\t"
    return ","


def _resolve_columns(first_row: list[str]) -> _ColumnIndices:
    first_row_lower = [c.strip().lower() for c in first_row]
    has_header = any(
        h in _PHONE_HEADERS or h in _SUPPLIER_HEADERS or h in _CONTACT_HEADERS
        for h in first_row_lower
    )
    if not has_header:
        return _ColumnIndices(
            phone_idx=0,
            supplier_idx=1 if len(first_row) > 1 else None,
            contact_idx=2 if len(first_row) > 2 else None,
            region_idx=None,
            lead_source_idx=None,
            supplier_stress_idx=None,
            notes_idx=None,
            has_header=False,
        )
    phone_idx = -1
    supplier_idx: int | None = None
    contact_idx: int | None = None
    region_idx: int | None = None
    lead_source_idx: int | None = None
    supplier_stress_idx: int | None = None
    notes_idx: int | None = None
    for idx, col_h in enumerate(first_row_lower):
        if col_h in _PHONE_HEADERS and phone_idx == -1:
            phone_idx = idx
        elif col_h in _SUPPLIER_HEADERS and supplier_idx is None:
            supplier_idx = idx
        elif col_h in _CONTACT_HEADERS and contact_idx is None:
            contact_idx = idx
        elif col_h in _REGION_HEADERS and region_idx is None:
            region_idx = idx
        elif col_h in _LEAD_SOURCE_HEADERS and lead_source_idx is None:
            lead_source_idx = idx
        elif col_h in _SUPPLIER_STRESS_HEADERS and supplier_stress_idx is None:
            supplier_stress_idx = idx
        elif col_h in _NOTES_HEADERS and notes_idx is None:
            notes_idx = idx
    if phone_idx == -1:
        phone_idx = 0
    return _ColumnIndices(
        phone_idx=phone_idx,
        supplier_idx=supplier_idx,
        contact_idx=contact_idx,
        region_idx=region_idx,
        lead_source_idx=lead_source_idx,
        supplier_stress_idx=supplier_stress_idx,
        notes_idx=notes_idx,
        has_header=True,
    )


def _cell(row_cells: list[str], col_i: int | None) -> str | None:
    if col_i is None or col_i < 0 or col_i >= len(row_cells):
        return None
    val = row_cells[col_i].strip()
    return val or None


def _parse_csv_row(
    row: list[str],
    columns: _ColumnIndices,
    campaign_id: str,
    now_iso: str,
) -> ContactRecord | None:
    raw_phone = _cell(row, columns.phone_idx) or ""
    e164 = normalize_phone_e164(raw_phone)
    if not e164:
        return None
    return ContactRecord(
        id=f"cnt_{uuid4().hex[:8]}",
        campaign_id=campaign_id,
        phone=e164,
        raw_phone=raw_phone,
        supplier_name=_cell(row, columns.supplier_idx),
        supplier_name_stress=_cell(row, columns.supplier_stress_idx),
        contact_name=_cell(row, columns.contact_idx),
        region=_cell(row, columns.region_idx),
        lead_source=_cell(row, columns.lead_source_idx),
        notes=_cell(row, columns.notes_idx),
        axes=CallAxes(
            tech_status="queued",
            funnel_stage="Ожидание дозвона",
            next_action="complete",
            refusal_status="active",
        ),
        retry_count=0,
        next_call_at=None,
        last_attempt_id=None,
        created_at=now_iso,
    )


def parse_contacts_csv(
    csv_text: str,
    existing_phones: set[str],
    campaign_id: str = "agro-procurement-default",
    *,
    now_iso: str,
) -> tuple[CSVImportResponse, list[ContactRecord]]:
    empty = CSVImportResponse(imported=[], duplicates_skipped=0, invalid_skipped=0)
    text = csv_text.lstrip("\ufeff").strip()
    if not text:
        return empty, []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return empty, []
    delimiter = _detect_delimiter(lines[0])
    rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter))
    if not rows:
        return empty, []

    columns = _resolve_columns(rows[0])
    start_row = 1 if columns.has_header else 0
    seen_in_batch: set[str] = set()
    imported: list[ContactRecord] = []
    duplicates_skipped = 0
    invalid_skipped = 0

    for row in rows[start_row:]:
        if not row or all(not c.strip() for c in row):
            continue
        contact = _parse_csv_row(row, columns, campaign_id, now_iso)
        if contact is None:
            invalid_skipped += 1
            continue
        if contact.phone in existing_phones or contact.phone in seen_in_batch:
            duplicates_skipped += 1
            continue
        seen_in_batch.add(contact.phone)
        imported.append(contact)

    response = CSVImportResponse(
        imported=imported,
        duplicates_skipped=duplicates_skipped,
        invalid_skipped=invalid_skipped,
    )
    return response, imported
