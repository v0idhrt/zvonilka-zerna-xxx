# Слайс `calls` (L2) — звонки, отказы и контекст касаний

## Цель

Хранилище сессий звонков и Базы отказов менеджера: идемпотентное создание
сессии по `attempt_id`, история завершённых касаний по телефону,
детерминированная сборка динамического контекста звонка (предприятие,
ударения TTS, источник, культура перезвона, сводка касаний), стоп-лист
отказов и возврат контакта в очередь обзвона.

## Слой и зависимости

- Слой: **L2**.
- Импорты: stdlib, `fastapi`, `pydantic`, `app.kernel.*`
  (`JsonStore`, `JsonCollection`, `SettingsManager`, `CallAxes`,
  `TechStatusType`, `NextActionType`, `RefusalStatusType`, `utc_now_iso`).
- Зависимости: `app.modules.campaigns.contracts` (`CampaignConfig`),
  `app.modules.speech.public` (`build_supplier_greeting_tts`,
  `format_crop_for_speech_prepositional`, `normalize_supplier_for_speech`),
  `app.modules.contacts.public` (`ContactRecord`, `ContactsService`).
- Публичный фасад: `public.py`.

## Владение JSON

- Эксклюзивно владеет `calls.json` и `refusals.json` в
  `backend/data/runtime/` через `CallsRepository` и `RefusalsRepository`
  поверх `JsonCollection` (сохраняют идентичность объектов в памяти).

## Маршруты

- `GET /api/refusals?campaign_id=...` — список карточек отказов.
- `PATCH /api/refusals/{refusal_id}` — разбор отказа менеджером
  (`pending`, `confirmed_stop`, `returned_to_queue`).

## Структура

- `contracts.py` — DTO звонка/отказа, реэкспорт осей `CallAxes` из ядра.
- `domain/context.py` — чистый сборщик контекста касаний без IO.
- `repo.py` / `refusals_repo.py` — репозитории `calls.json` / `refusals.json`.
- `service.py` — `CallsService`; `router.py` — тонкие FastAPI-обработчики.
