from __future__ import annotations

from typing import TypedDict

from app.modules.campaigns.contracts import KBDocument


class KBSearchHit(TypedDict):
    """Результат live-поиска по базе знаний."""

    doc_id: str
    doc_title: str
    format: str
    score: float
    snippet: str


__all__ = ["KBDocument", "KBSearchHit"]
