from __future__ import annotations

import csv
import io
import json
import re

from app.modules.campaigns.contracts import KBDocument

_TOKEN_RE = re.compile(r"[0-9a-zA-Zа-яА-ЯёЁ]+")
_STOPWORDS = {
    "и",
    "в",
    "на",
    "по",
    "для",
    "из",
    "за",
    "или",
    "что",
    "как",
    "какой",
    "какая",
    "какие",
    "сколько",
    "есть",
    "ли",
    "при",
    "от",
    "до",
    "с",
    "без",
}


def tokenize(text: str) -> list[str]:
    tokens = [t.lower().replace("ё", "е") for t in _TOKEN_RE.findall(text)]
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


def stem_ru(token: str) -> str:
    if len(token) >= 6:
        return token[:5]
    if len(token) == 5:
        return token[:4]
    return token


def extract_chunks(doc: KBDocument) -> list[str]:
    content = doc.content.strip()
    if not content:
        return []

    if doc.format == "csv":
        try:
            reader = csv.DictReader(io.StringIO(content))
            chunks: list[str] = []
            for row in reader:
                parts = [f"{k}: {v}" for k, v in row.items() if k and v is not None and str(v).strip()]
                if parts:
                    chunks.append(" | ".join(parts))
            if chunks:
                return chunks
        except Exception:
            pass

    if doc.format == "json":
        try:
            parsed = json.loads(content)
            if isinstance(parsed, list):
                return [json.dumps(item, ensure_ascii=False) for item in parsed]
            if isinstance(parsed, dict):
                return [
                    f"{k}: {json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v}"
                    for k, v in parsed.items()
                ]
        except Exception:
            pass

    # Markdown or plain text: group table rows with header and keep heading context
    lines = content.splitlines()
    chunks = []
    current_heading = doc.title
    table_header = ""
    paragraph_buf: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_buf:
            joined = " ".join(paragraph_buf).strip()
            if joined:
                chunks.append(f"[{current_heading}] {joined}")
            paragraph_buf.clear()

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush_paragraph()
            table_header = ""
            continue
        if line.startswith("#"):
            flush_paragraph()
            current_heading = line.lstrip("#").strip() or doc.title
            continue
        if line.startswith("|") and line.endswith("|"):
            flush_paragraph()
            # Skip markdown separator row | :---: |
            if re.fullmatch(r"[\|\s:\-]+", line):
                continue
            if not table_header:
                table_header = line
                continue
            chunks.append(f"[{current_heading}] {table_header} -> {line}")
            continue
        if line.startswith(("-", "*", "•")):
            flush_paragraph()
            chunks.append(f"[{current_heading}] {line}")
            continue
        paragraph_buf.append(line)

    flush_paragraph()
    return chunks or [content[:600]]
