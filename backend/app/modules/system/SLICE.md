# Слайс `system` (L5) — Healthcheck, управление ключами и их ротация

## Цель
Проверка состояния конфигурации сервиса (`GET /api/health`), публичное чтение
и обновление учётных данных интеграций с персистентностью в `.env`
(`/api/settings/credentials`, `/api/system/credentials`), а также безопасная
инвалидация кешей и привязанных агентов ElevenLabs при ротации API-ключа.

## Слой и зависимости
- Слой: **L5** (системный слайс верхнего уровня).
- Разрешённые импорты: stdlib, `fastapi`, `pydantic`, `app.kernel.*`
  (`CredentialsUpdateRequest`, `HealthResponse`, `SettingsManager`,
  `EventBus`, `CredentialsRotated`), `app.modules.campaigns.public`
  (`CampaignRepository`), `app.modules.voice.public` (`VoiceService`).
- Публичный фасад: `public.py` (`CredentialsUpdateRequest`, `HealthResponse`,
  `SystemService`, `router`).
- Собственных JSON-файлов не имеет: настройки хранятся в `.env` через
  `SettingsManager`, а синхронизированные агенты — в `campaigns.json` (L1).

## Маршруты (`/api`, 4 HTTP-операции)
- `GET /api/health` (`get_health`) — статус конфигурации интеграций.
- `POST /api/settings/credentials` (`update_credentials`) — обновление ключей.
- `GET /api/system/credentials` (`read_system_credentials`) — публичные поля
  и маски секретов (`secret_masks`).
- `PUT /api/system/credentials` (`put_system_credentials`) — обновление
  с ответом `{"ok": true, ...health}`.

## Ротация ключей
При смене `elevenlabs_api_key` вызываются `campaigns_repo.invalidate_all_synced_agents()`,
`voice_service.reset_caches()` (если сервис внедрён) и событие `events.credentials_rotated.emit(...)`.

## Структура
- `contracts.py` — реэкспорт DTO `CredentialsUpdateRequest`, `HealthResponse`.
- `service.py` — `SystemService` с логикой health и ротации учётных данных.
- `router.py` — тонкий FastAPI `APIRouter` через `Depends(_get_service)`.
