# Слайс `telephony` (L4) — Voximplant RU / Asterisk ARI адаптеры и вебхуки

## Цель

Оркестрация телефонии через выбираемого провайдера (`voximplant_ru` или
`asterisk`): проверка подключения, caller-id из настроек и кампаний, исходящий
вызов с проверкой стоп-листа и динамическим контекстом, завершение сессии и
идемпотентный приём вебхуков PBX `/api/webhooks/{voximplant,asterisk}/call-event`
с делегированием в `PostcallCompletePort`.

## Слой и зависимости

- Слой: **L4**.
- Импорты: stdlib, `fastapi`, `httpx`, `pydantic`, `app.kernel.*`
  (`SettingsManager`, `IdempotencyStore`, `TechStatusType`, `utc_now_iso`).
- Зависимости (только `public`): `speech` (`normalize_phone_e164`),
  `campaigns` (`CampaignConfig`, `CampaignsService`), `contacts`
  (`ContactCallOutcomeUpdate`, `ContactsService`), `calls`
  (`CallRecord`, `CallsService`, `TranscriptTurn`).
- Порт `PostcallCompletePort` объявлен локально без импорта `postcall`
  и связывается через `bind_postcall_port(...)` в `bootstrap`.
- Файлы: `adapter.py` (Voximplant RU), `asterisk_adapter.py` (ARI REST),
  `asterisk_operations.py` (dial/hangup ARI), `event_handler.py` (вебхуки).

## Владение JSON

- Собственных JSON-файлов нет; идемпотентность вебхуков хранится
  в `idempotency.json` через `IdempotencyStore` ядра
  (`voximplant_events`, `asterisk_events`).

## Маршруты

- `POST /api/telephony/connect` (`?provider=`) — проверка подключения провайдера.
- `GET /api/telephony/caller-ids` (`?provider=`) — список доступных caller-id.
- `GET /api/telephony/asterisk/endpoints` — список endpoint'ов Asterisk ARI.
- `POST /api/telephony/voximplant/dial` — исходящий вызов Voximplant RU.
- `POST /api/telephony/voximplant/hangup` — завершение сессии Voximplant RU.
- `POST /api/telephony/asterisk/dial` — исходящий вызов Asterisk ARI.
- `POST /api/telephony/asterisk/hangup` — завершение канала Asterisk ARI.
- `POST /api/telephony/dial` — единый вызов с выбором провайдера.
- `POST /api/telephony/hangup` — единое завершение с выбором провайдера.
- `POST /api/webhooks/voximplant/call-event` — идемпотентный вебхук Voximplant.
- `POST /api/webhooks/asterisk/call-event` — идемпотентный вебхук Asterisk.
