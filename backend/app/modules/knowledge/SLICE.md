# Слайс `knowledge` (L2) — база знаний и live-поиск

## Цель

Чистый доменный движок базы знаний для live-инструмента `search_kb`:
- разбиение документов Markdown, CSV, JSON и plain text на чанки;
- токенизация, фильтрация русских стоп-слов и русский стемминг;
- скоринг чанков по вхождению подстроки, точному токену, стему и
  покрытию нескольких токенов запроса с бонусом за совпадение заголовка;
- возврат краткого обзора документов при пустом запросе.

## Слой и зависимости

- Слой: **L2**.
- Импорты: только stdlib, `app.kernel.*` и
  `app.modules.campaigns.contracts` (`KBDocument`).
- Запрещены `app.models.*`, `app.services.*`, `app.storage`, `app.config`,
  `app.bootstrap`, `fastapi`, `httpx` и любые IO-операции.
- Публичный фасад: `public.py` (`KBSearchHit`, `extract_chunks`,
  `search_kb_documents`).

## Владение данными

- JSON-файлы: **отсутствуют** (слайс не владеет состоянием, не использует
  `kernel.json_store` и не имеет `repo.py`, `service.py`, `router.py`).
- Сетевые вызовы и внешние сервисы: **отсутствуют**.
- Документы `KBDocument` приходят снаружи (из `campaigns` / вызова инструмента).

## Структура

- `contracts.py` — `KBSearchHit` (TypedDict) и реэкспорт `KBDocument`.
- `domain/chunker.py` — `tokenize`, `stem_ru`, `extract_chunks`.
- `domain/search.py` — `search_kb_documents` (чистый детерминированный поиск).
