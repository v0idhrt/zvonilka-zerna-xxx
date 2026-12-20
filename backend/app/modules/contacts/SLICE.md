# Слайс `contacts` (L2) — контакты поставщиков и импорт CSV

## Цель

Хранилище контактов поставщиков для обзвона: импорт CSV (JSON и multipart),
нормализация телефонов в E.164, дедупликация по номеру внутри батча и среди
уже сохранённых контактов, а также применение исходов звонков и отказов к
очереди контактов.

## Слой и зависимости

- Слой: **L2**.
- Импорты: stdlib, `fastapi`, `pydantic`, `app.kernel.*`
  (`JsonStore`, `JsonCollection`, `CallAxes`, `utc_now_iso`) и
  `app.modules.speech.public` (`normalize_phone_e164`).
- Публичный фасад: `public.py` (`ContactRecord`, `CSVImportJsonRequest`,
  `CSVImportResponse`, `ContactCallOutcomeUpdate`, `parse_contacts_csv`,
  `ContactsRepository`, `ContactsService`, `router`).

## Владение JSON

- Эксклюзивно владеет файлом `contacts.json` в `backend/data/runtime/`.
- Доступ к хранилищу — только через `ContactsRepository` поверх
  `JsonCollection` (сохраняет идентичность объектов в памяти).

## Маршруты

- `GET /api/contacts?campaign_id=...` — список контактов (опциональный фильтр).
- `POST /api/contacts/import-csv` — импорт CSV: `application/json`
  (`{"csv_text", "campaign_id"}`) или `multipart/form-data` (файл `file` /
  поле `csv_text` + `campaign_id`).

## Структура

- `contracts.py` — DTO `ContactRecord`, `CSVImportJsonRequest`,
  `CSVImportResponse`, `ContactCallOutcomeUpdate`.
- `domain/csv_parser.py` — чистый парсер CSV без IO.
- `repo.py` — `ContactsRepository` над `contacts.json`.
- `service.py` — `ContactsService`, оркестрация импорта и обновлений.
- `router.py` — тонкие FastAPI-обработчики через `Request`.
