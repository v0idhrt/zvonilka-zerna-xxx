# Слайс `tools` (L3) — прокси live-инструментов, вебхук ElevenLabs и тестер HTTP

## Цель

Единый исполнитель live-инструментов агента: поиск по Базе знаний, чистый
1:N upsert позиций (`upsert_offer_item`), запись перезвона (`schedule_callback`),
досыл (`send_followup_message`) и
внешние REST-действия кампании с таймаутом `<= 3.0 с`, идемпотентностью
(`idempotency_key`) и разбором `409 Conflict` (слоты + инструкция агенту).
Также вебхук инструментов ElevenLabs и тест HTTP-инструмента из UI.

## Слой и зависимости

- Слой: **L3**.
- Импорты: stdlib, `fastapi`, `httpx`, `pydantic`, `app.kernel.*`
  (`HttpClientFactory`, `IdempotencyStore`, `utc_now_iso`).
- Зависимости: `app.modules.campaigns.public`, `app.modules.knowledge.public`,
  `app.modules.calls.public`, `app.modules.messaging.public`,
  `app.modules.extraction.public` (`resolve_callback_iso` для `schedule_callback`).
- Публичный фасад: `public.py` (контракты, `ToolsService`, `router`).

## Владение JSON

- Собственных JSON-файлов нет. Использует `CallsService`, `CampaignsService`,
  `MessagingService` и `IdempotencyStore` (`idempotency.json`).

## Маршруты

- `POST /api/tools/execute` — единое исполнение инструмента по `ToolExecuteRequest`.
- `POST /api/webhooks/elevenlabs/tool/{tool_name}` — вебхук ElevenLabs
  (обёрнутое `{"parameters": {...}}` или «плоское» тело, query `attempt_id`/`campaign_id`).
- `POST /api/tools/test-http` — безопасный тест HTTP-инструмента (симуляция
  `demo.invalid` / `example.invalid`, локальный `/mock-external/*` без сети).

## Структура

- `contracts.py` — DTO `ToolExecuteRequest`, `ToolExecuteResponse`, `HTTPToolTest`.
- `domain/offer_upsert.py` — чистые 1:N upsert и ключ идемпотентности.
- `domain/callback_schedule.py` — чистый `schedule_callback`: валидация
  `callback_at`, резолв ISO в часовом поясе кампании, запись полей и provenance.
- `external_http.py` — вызов внешних REST-действий, таймаут, `409`, дедупликация.
- `http_tester.py` — тестер HTTP-инструмента.
- `service.py` / `router.py` — `ToolsService` и тонкие FastAPI-обработчики.
