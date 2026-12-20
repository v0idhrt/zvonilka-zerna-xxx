# Слайс `dialer` (L5) — автономный обзвон, рабочие окна и `dialer_state.json`

## Цель
Автономная очередь исходящего обзвона по кампаниям: рабочие окна в часовом
поясе кампании, лимит параллельных дозвонов, стоп-лист отказов, ретраи и
запланированные перезвоны, ручной и фоновый тик каждые 15 секунд.

## Слой и зависимости
- Слой: **L5**.
- Импорты: stdlib, `fastapi`, `pydantic`, `app.kernel.*` (`CampaignDeleted`,
  `EventBus`, `JsonStore`, `parse_iso_utc`, `utc_now_iso`).
- Зависимости: `app.modules.campaigns.public` (`CampaignConfig`,
  `CampaignsService`, `DeliveryConfig`, `DialerTogglePort`),
  `app.modules.contacts.public` (`ContactRecord`, `ContactsService`),
  `app.modules.calls.public` (`CallsService`).
- Публичный фасад: `public.py`.

## Владение JSON
- Эксклюзивно владеет `dialer_state.json` через `DialerRepository` поверх
  `JsonStore`: `enabled`, `concurrency`, `total_dialed`, `last_tick_at`,
  `last_error` по `campaign_id`.
- Подписка на `CampaignDeleted` автоматически удаляет состояние кампании.

## Порт `OutboundDialPort`
- `dial_contact(campaign, to, caller_id, supplier_name, lead_source, attempt_id)`
  разрывает зависимость от L4 `telephony`; внедряется через `bind_dial_port`.

## Мобильная очередь (`asterisk_mobile`)
- Эффективная параллельность всегда `1` (запрос `concurrency=20` клампится).
- Тики кампании сериализуются per-campaign lock; пауза не перезаписывается старым тиком.
- `{ok:false, deferred:true, reason:...}` не считается попыткой: контакт и счётчики
  сохраняются, `skipped_reason`/`last_error` показывают причину.
- Быстрый вебхук не затирается устаревшим сохранением контакта; id попыток уникальны.

## Маршруты (`/api/dialer`, 4 пути)
- `GET /api/dialer/status` — статус всех кампаний.
- `POST /api/dialer/{campaign_id}/start` — включить обзвон и `concurrency`.
- `POST /api/dialer/{campaign_id}/pause` — поставить обзвон на паузу.
- `POST /api/dialer/{campaign_id}/tick` — один проход планировщика.
