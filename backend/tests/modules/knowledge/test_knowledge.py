from __future__ import annotations

from app.modules.campaigns.contracts import KBDocument
from app.modules.knowledge import public
from app.modules.knowledge.domain.chunker import extract_chunks, stem_ru, tokenize
from app.modules.knowledge.public import extract_chunks as public_extract_chunks
from app.modules.knowledge.public import search_kb_documents


def test_public_all_exports_knowledge_contract() -> None:
    expected = {"KBSearchHit", "extract_chunks", "search_kb_documents"}
    assert set(public.__all__) == expected
    for name in expected:
        assert hasattr(public, name)
    assert public_extract_chunks is extract_chunks


def test_tokenize_and_stem_ru() -> None:
    assert tokenize("Закупочная цена пшеницы, ёжик и в на МОСКВЕ!") == [
        "закупочная",
        "цена",
        "пшеницы",
        "ежик",
        "москве",
    ]
    assert stem_ru("пшеницы") == "пшени"
    assert stem_ru("пшеница") == "пшени"
    assert stem_ru("цена") == "цена"
    assert stem_ru("класс") == "клас"


def test_extract_chunks_markdown_headings_table_and_lists() -> None:
    doc = KBDocument(
        id="kb-md",
        title="Прайс закупки",
        format="markdown",
        content=(
            "# Пшеница 3 класс\n"
            "Цена: 15000 руб/т\n"
            "\n"
            "- Влажность до 14%\n"
            "| Показатель | Норма |\n"
            "|---|---|\n"
            "| Влажность | 14% |\n"
        ),
    )
    chunks = extract_chunks(doc)
    assert chunks == [
        "[Пшеница 3 класс] Цена: 15000 руб/т",
        "[Пшеница 3 класс] - Влажность до 14%",
        "[Пшеница 3 класс] | Показатель | Норма | -> | Влажность | 14% |",
    ]


def test_extract_chunks_csv_rows_and_json_objects() -> None:
    csv_doc = KBDocument(
        id="kb-csv",
        title="Прайс CSV",
        format="csv",
        content="культура,класс,цена\nПшеница,3,15000\nЯчмень,2,12000\n",
    )
    assert extract_chunks(csv_doc) == [
        "культура: Пшеница | класс: 3 | цена: 15000",
        "культура: Ячмень | класс: 2 | цена: 12000",
    ]

    json_doc = KBDocument(
        id="kb-json",
        title="Прайс JSON",
        format="json",
        content='{"культура": "Пшеница", "класс": 3, "условия": {"влажность": 14}}',
    )
    assert extract_chunks(json_doc) == [
        "культура: Пшеница",
        "класс: 3",
        'условия: {"влажность": 14}',
    ]

    json_list_doc = KBDocument(
        id="kb-json-list",
        title="Список",
        format="json",
        content='[{"культура": "Пшеница"}, {"культура": "Ячмень"}]',
    )
    assert extract_chunks(json_list_doc) == [
        '{"культура": "Пшеница"}',
        '{"культура": "Ячмень"}',
    ]


def test_markdown_search_handles_russian_inflected_query() -> None:
    documents = [
        KBDocument(
            id="kb-md",
            title="Прайс закупки",
            format="markdown",
            content=(
                "# Пшеница 3 класс\n"
                "Цена: 15000 руб/т\n"
                "\n"
                "# Ячмень 2 класс\n"
                "Цена: 12000 руб/т\n"
            ),
        ),
        KBDocument(
            id="kb-other",
            title="Логистика",
            format="text",
            content="Доставка до элеватора включена в стоимость.",
        ),
    ]
    hits = search_kb_documents(documents, "закупочная цена пшеницы")
    assert hits
    assert hits[0]["doc_id"] == "kb-md"
    assert hits[0]["doc_title"] == "Прайс закупки"
    assert "Пшеница 3 класс" in hits[0]["snippet"]
    assert hits[0]["score"] > 0
    assert all(hit["doc_id"] != "kb-other" for hit in hits)


def test_csv_and_json_search_hits() -> None:
    documents = [
        KBDocument(
            id="kb-csv",
            title="Прайс CSV",
            format="csv",
            content="культура,класс,цена\nПшеница,3,15000\nЯчмень,2,12000\n",
        ),
        KBDocument(
            id="kb-json",
            title="Прайс JSON",
            format="json",
            content='{"культура": "Пшеница", "условия": {"влажность": 14}}',
        ),
    ]
    csv_hits = search_kb_documents(documents, "закупочная цена пшеницы", top_k=1)
    assert len(csv_hits) == 1
    assert csv_hits[0]["doc_id"] in {"kb-csv", "kb-json"}
    assert csv_hits[0]["format"] in {"csv", "json"}
    assert search_kb_documents(documents, "ячмень", top_k=2)[0]["doc_id"] == "kb-csv"
    humidity_hits = search_kb_documents(documents, "влажность", top_k=2)
    assert humidity_hits[0]["doc_id"] == "kb-json"
    assert "влажность" in humidity_hits[0]["snippet"]


def test_empty_query_fallback_and_top_k_limit() -> None:
    documents = [
        KBDocument(id=f"kb-{index}", title=f"Документ {index}", content=f"Текст {index}")
        for index in range(1, 5)
    ]
    assert search_kb_documents([], "пшеница") == []
    fallback = search_kb_documents(documents, "   ")
    assert len(fallback) == 3
    assert [hit["doc_id"] for hit in fallback] == ["kb-1", "kb-2", "kb-3"]
    assert all(hit["score"] == 1.0 for hit in fallback)
    assert fallback[0]["snippet"] == "[Документ 1] Текст 1"
    empty_doc = KBDocument(id="kb-empty", title="Пусто", content="")
    empty_hits = search_kb_documents([empty_doc], "")
    assert empty_hits[0]["snippet"] == ""
    assert search_kb_documents(documents, "несуществующее") == []
