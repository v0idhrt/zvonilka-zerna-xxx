# Слайс `workspace` (L5) — BFF-мост рабочей области фронтенда (`/api/workspace*`)

## Цель

Инкапсулировать двустороннюю проекцию между Zero-Code рабочей областью фронтенда (`ui_workspace.json`) и доменными слайсами бэкенда (`campaigns`, `contacts`, `calls`), включая гидрацию, наложение живых данных, компиляцию сценариев/контактов, управление дайлером и подтверждение отказов.

## Слой и зависимости

- Слой: **L5**.
- Импорты: stdlib, `fastapi`, `httpx`, `pydantic`, `app.kernel.*`,
  `app.modules.speech.public` (`normalize_phone_e164`),
  `app.modules.campaigns.public` (`CampaignConfig`, `CampaignsService`, модели схемы),
  `app.modules.contacts.public` (`ContactRecord`, `ContactsService`),
  `app.modules.calls.public` (`CallRecord`, `CallsService`, `RefusalRecord`, `ToolCallLog`).
- Порты для изоляции от телефонии и дайлера: `WorkspaceTelephonyPort` (`list_caller_ids`) и `WorkspaceDialerPort` (`get_campaign_state`, `set_campaign_enabled`).
- Профили телефонии: управляемые `voximplant_ru` (`PROFILE`), `asterisk` (`ASTERISK_PROFILE`) и `asterisk_mobile` (`ASTERISK_MOBILE_PROFILE`, `name='Мой телефон'`, `lines='1'`, пустой `caller_id`, `concurrency=1`), все проецируются в `telephony`, а `meta` содержит `telephony_provider` и `asterisk_configured`. Мобильный профиль не имитирует подключение, его запуск выполняет только явный вызов дайлера.
- Публичный фасад: `public.py`.

## Владение JSON

- Эксклюзивный файл: `ui_workspace.json` (`WorkspaceRepository`).

## Маршруты (2 пути, 3 операции)

- `GET /api/workspace` — чтение сохранённой рабочей области или первичного overlay.
- `POST /api/workspace/hydrate` — гидрация и сохранение снимка рабочей области с наложением бэкенда.
- `PUT /api/workspace` — компиляция кампаний, контактов, флагов дайлера, подтверждение отказов и опциональный `sync_elevenlabs`.

## Структура

- `contracts.py` — `WorkspaceSnapshot`, `WorkspaceUpdate`, `WorkspaceTelephonyPort`, `WorkspaceDialerPort`.
- `repo.py` — `WorkspaceRepository` над `JsonStore` для `ui_workspace.json`.
- `domain/` — чистые функции без IO: `constants.py`, `primitives.py`, `campaign_projection.py`, `call_projection.py`, `scenario_compiler.py`, `campaign_compiler.py`, `contact_compiler.py`, `overlay.py`.
- `service.py` — `WorkspaceService`; `router.py` — тонкие FastAPI-обработчики.
