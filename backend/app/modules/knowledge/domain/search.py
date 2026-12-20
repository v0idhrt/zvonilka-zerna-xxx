from __future__ import annotations

from typing import Any

from app.modules.campaigns.contracts import KBDocument
from app.modules.knowledge.domain.chunker import extract_chunks, stem_ru, tokenize


def search_kb_documents(
    documents: list[KBDocument],
    query: str,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    clean_query = query.strip()
    if not documents:
        return []
    if not clean_query:
        # Return brief overview of available documents
        return [
            {
                "doc_id": doc.id,
                "doc_title": doc.title,
                "format": doc.format,
                "score": 1.0,
                "snippet": extract_chunks(doc)[0] if extract_chunks(doc) else doc.content[:300],
            }
            for doc in documents[:top_k]
        ]

    q_norm = clean_query.lower().replace("ё", "е")
    q_tokens = tokenize(clean_query)
    q_stems = {stem_ru(t) for t in q_tokens}

    scored: list[dict[str, Any]] = []
    for doc in documents:
        title_norm = doc.title.lower().replace("ё", "е")
        title_tokens = set(tokenize(doc.title))
        title_stems = {stem_ru(t) for t in title_tokens}
        title_bonus = 0.0
        for qt in q_tokens:
            if qt in title_tokens:
                title_bonus += 1.5
            elif stem_ru(qt) in title_stems:
                title_bonus += 0.8

        for chunk in extract_chunks(doc):
            c_norm = chunk.lower().replace("ё", "е")
            c_tokens = set(tokenize(chunk))
            c_stems = {stem_ru(t) for t in c_tokens}

            score = 0.0
            if q_norm in c_norm:
                score += 6.0
            for qt in q_tokens:
                if qt in c_tokens:
                    score += 3.0
                elif qt in c_norm:
                    score += 2.0
                elif stem_ru(qt) in c_stems:
                    score += 1.6
            # Also reward multi-token coverage
            matched_stems = len(q_stems & c_stems)
            if matched_stems >= 2:
                score += matched_stems * 0.8

            if score > 0:
                scored.append(
                    {
                        "doc_id": doc.id,
                        "doc_title": doc.title,
                        "format": doc.format,
                        "score": round(score + title_bonus, 2),
                        "snippet": chunk,
                    }
                )

    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[: max(1, top_k)]
