# Слайс `campaigns` (L1)

## Цель
Zero-Code конструктор кампаний из 5 блоков (диалоговая база знаний, 1:1 поля,
таблица 1:N, правила воронки, внешние действия и доставка), сид кампании
«Агро-закупки» и компиляция конфигурации в системный промпт и инструменты
ElevenLabs Conversational AI.

## Слой и зависимости
- Слой: **L1** (фундаментальный слайс, зависит только от `app.kernel.*`, stdlib, `fastapi` и `pydantic`).
- Межмодульных импортов из других слайсов нет.
- Публичный фасад: `public.py` (модели, порты, компилятор, репозиторий, сервис, `router`).

## Состояние и JSON-файлы
- Эксклюзивно владеет файлом `campaigns.json` через `CampaignRepository` поверх `JsonStore`/`JsonCollection`.
- При первом запуске автоматически создаёт и сохраняет кампанию `agro-procurement-default`.
- `invalidate_all_synced_agents()` сбрасывает `elevenlabs_agent_id` и `last_synced_at` при ротации ключей.
- Удаление кампании публикует событие `CampaignDeleted` в `app.kernel.events.EventBus`.

## Порты (разрыв зависимостей от L3 `voice` и L5 `dialer`)
- `AgentSyncPort.sync_campaign_agent(campaign) -> SyncAgentResponse` — синхронизация агента ElevenLabs.
- `DialerTogglePort.set_campaign_enabled(campaign_id, enabled)` — переключение автообзвона.
- Порты внедряются через `bind_agent_sync` / `bind_dialer_toggle` при сборке контейнера.

## Маршруты (`/api/campaigns`, 4 пути / 8 HTTP-операций)
- `GET /api/campaigns`, `POST /api/campaigns`
- `GET /api/campaigns/{campaign_id}`, `PUT /api/campaigns/{campaign_id}`
- `PATCH /api/campaigns/{campaign_id}`, `DELETE /api/campaigns/{campaign_id}`
- `POST /api/campaigns/{campaign_id}/kb/upload` (multipart: `file`, `title`)
- `POST /api/campaigns/{campaign_id}/sync-agent`

## Структура
- `contracts.py` — Pydantic-модели 5 блоков кампании и Protocol-порты.
- `domain/seed_kb_data.py` и `domain/seed_agro.py` — сид «ЮгАгро» 1:1 с эталоном.
- `domain/compiler_prompt.py` и `domain/compiler_tools.py` — компилятор промпта и тулов.
- `repo.py` — типизированный репозиторий `campaigns.json`.
- `service.py` — CRUD, PATCH-слияние, загрузка БЗ, синк агента.
- `router.py` — тонкие FastAPI-обработчики через `Depends`.
