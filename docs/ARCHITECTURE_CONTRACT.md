# Архитектурный контракт скелета платформы (`zvonilka-zerna-xxx`)

Этот документ — **единый контракт** между `backend/` (Python FastAPI), `voximplant/` (VoxEngine JS) и `web/` (Vite + React + TS WebRTC-стенд). Оба модуля обязаны строго соблюдать имена маршрутов и JSON-полей ниже.

---

## 1. Структура репозитория и зоны ответственности

- `backend/` — Python 3.11+ (`uv` + `FastAPI` + `Pydantic v2` + `httpx` + `phonenumbers`), порт `8000`.
- `voximplant/` — сценарий `voxengine_elevenlabs_bridge.js` для `voximplant.ru` (`require(Modules.ElevenLabs)` + русский SIP/PSTN + идемпотентные вебхуки `onCallEvent`).
- `web/` — Vite + React + TypeScript + `@elevenlabs/client`, порт `5173` (Vite dev proxy проксирует `/api` и `/mock-external` на `http://127.0.0.1:8000`).

---

## 2. 4 независимые оси результата (строго по ТЗ)

Везде в API и ответах `CallResult` используются ровно эти значения:

1. `tech_status`: `"queued" | "dialing" | "ringing" | "answered" | "busy" | "no_answer" | "rejected" | "failed"`
2. `funnel_stage`: `string` (этап из `campaign.funnel_rules.stages`, базовые: `"Нецелевой"`, `"Целевой без товара"`, `"Будет продавать позже"`, `"Перезвонить вечером"`, `"Есть товар — узнаём цены"`, `"Требует проверки"`)
3. `next_action`: `"complete" | "retry" | "callback_evening" | "schedule_date" | "manager_review"`
4. `refusal_status`: `"active" | "refused_non_target" | "refused_do_not_call"`

---

## 3. Декларативная схема кампании (5 Zero-Code блоков)

Объект `CampaignConfig`:

```json
{
  "id": "agro-procurement-default",
  "name": "Менеджер по закупкам сельхозпродукции",
  "elevenlabs_agent_id": null,
  "last_synced_at": null,
  "dialog_kb": {
    "agent_name": "Елена",
    "company_name": "АгроТрейд-Закупка",
    "role": "Менеджер по закупкам зерновых и масличных культур",
    "goal": "Квалифицировать сельхозпредприятие, договориться о перезвоне или собрать коммерческие условия по всем культурам в наличии (1:N): объём, цена за тонну, НДС, качество и условия отгрузки.",
    "first_message": "Здравствуйте! Это Елена, отдел закупок компании АгроТрейд. Подскажите, вы занимаетесь продажей зерновых — есть сейчас объёмы на продажу?",
    "script_guidelines": [
      "Говори естественно, короткими фразами по 1–2 предложения.",
      "Перепроверяй устно ключевые цифры (объём, цену, НДС). Если за 2 попытки не удалось уточнить цифру — вежливо заверши и передай менеджеру.",
      "Никогда не выдумывай цены, НДС или ГОСТы — сверяйся через инструмент search_knowledge_base и внешние REST-инструменты.",
      "Если внешний запрос занимает время, скажи: «Секунду, уточню информацию».",
      "Устно подтверждай бронь слота отгрузки ТОЛЬКО после получения подтверждённого booking_id от инструмента.",
      "При отказе вежливо уточни/определи причину (не занимаются сельхозкой или просят больше не звонить) и попрощайся."
    ],
    "objection_handlers": {
      "Дорого / низкая цена": "Сверь ориентир цены в БЗ через search_knowledge_base и уточни проходную цену поставщика и базис (самовывоз или доставка).",
      "Сейчас занят": "Предложи перезвонить сегодня вечером и зафиксируй точное удобное время.",
      "Урожай позже": "Уточни ориентировочную дату после уборки, чтобы запланировать звонок."
    },
    "kb_documents": [
      {
        "id": "kb-agro-prices",
        "title": "Закупочный прайс и базисы приёмки",
        "format": "markdown",
        "content": "..."
      }
    ]
  },
  "schema_config": {
    "fields": [
      { "name": "supplier_name", "label": "Предприятие", "type": "string", "required": false },
      { "name": "contact_name", "label": "Контактное лицо", "type": "string", "required": false },
      { "name": "callback_at", "label": "Дата/время перезвона", "type": "datetime", "required": false },
      { "name": "elevator_booking_id", "label": "ID брони слота элеватора", "type": "string", "required": false }
    ],
    "items_table": {
      "name": "offers",
      "label": "Товарные позиции (1:N)",
      "columns": [
        { "name": "crop", "label": "Продукция", "type": "string", "required": true },
        { "name": "volume_tons", "label": "Объём (т)", "type": "number", "required": true },
        { "name": "price_rub_per_ton", "label": "Цена, ₽/т", "type": "number", "required": true },
        { "name": "vat_mode", "label": "НДС", "type": "enum", "enum_values": ["Включён", "Без НДС"], "required": false },
        { "name": "quality", "label": "Качество", "type": "string", "required": false },
        { "name": "delivery_terms", "label": "Отгрузка", "type": "enum", "enum_values": ["Самовывоз", "Доставка"], "required": false }
      ]
    }
  },
  "funnel_rules": {
    "stages": [
      "Нецелевой",
      "Целевой без товара",
      "Будет продавать позже",
      "Перезвонить вечером",
      "Есть товар — узнаём цены",
      "Требует проверки"
    ],
    "rules": [
      {
        "id": "rule-missing-price",
        "description": "Если есть позиции, но по любой позиции пустая цена или объём → Требует проверки",
        "condition": "any_item_missing_required",
        "target_stage": "Требует проверки",
        "next_action": "manager_review"
      }
    ]
  },
  "actions": [
    {
      "name": "check_market_quotations",
      "description": "Запросить актуальные лимиты и максимальные закупочные цены элеватора по культуре.",
      "kind": "read",
      "method": "GET",
      "url": "http://127.0.0.1:8000/mock-external/quotations",
      "timeout_ms": 3000,
      "parameters_schema": {
        "type": "object",
        "properties": {
          "crop": { "type": "string", "description": "Название культуры (например, Пшеница, Ячмень)" },
          "simulate_slow_ms": { "type": "integer", "description": "Опциональная задержка для теста реплики-связки >1с" }
        },
        "required": ["crop"]
      }
    },
    {
      "name": "reserve_elevator_slot",
      "description": "Транзакционная бронь окна выгрузки на элеваторе (с idempotency_key и обработкой 409 Conflict). Устно подтверждать только после получения booking_id!",
      "kind": "write",
      "method": "POST",
      "url": "http://127.0.0.1:8000/mock-external/elevator-slots/reserve",
      "timeout_ms": 3000,
      "use_idempotency_key": true,
      "parameters_schema": {
        "type": "object",
        "properties": {
          "supplier_name": { "type": "string", "description": "Название поставщика" },
          "crop": { "type": "string", "description": "Культура" },
          "volume_tons": { "type": "number", "description": "Объём в тоннах" },
          "slot_time": { "type": "string", "description": "Желаемое время слота, например 10:00 или 14:00 (слот 10:00 занят и вернёт 409 Conflict)" }
        },
        "required": ["crop", "slot_time"]
      }
    }
  ],
  "delivery": {
    "provider": "voximplant_ru",
    "caller_id": "+74950000000",
    "timezone": "Europe/Moscow",
    "work_window_start": "09:00",
    "work_window_end": "20:00",
    "max_retries": 3,
    "retry_interval_minutes": 30,
    "silence_hangup_seconds": 8
  }
}
```

---

## 4. Контракты REST эндпоинтов (`backend/`, порт `8000`)

### 4.1. Здоровье и настройки ключей
- `GET /api/health`
  - Ответ:
    ```json
    {
      "status": "ok",
      "elevenlabs_configured": true,
      "elevenlabs_voice_id": "21m00Tcm4TlvDq8ikWAM",
      "elevenlabs_llm_model": "gemini-2.0-flash",
      "voximplant_configured": false,
      "postcall_llm_configured": false
    }
    ```
- `POST /api/settings/credentials`
  - Тело: `{ "elevenlabs_api_key": "...", "elevenlabs_voice_id": "...", "elevenlabs_llm_model": "...", "voximplant_account_id": "...", "voximplant_api_key": "..." }` (любые поля опциональны; сохраняет в память процесса и локальный gitignored `backend/.env`).
  - Ответ: тот же формат, что `GET /api/health`.

### 4.2. Кампании и синк в ElevenLabs Agents
- `GET /api/campaigns` → `CampaignConfig[]`
- `GET /api/campaigns/{campaign_id}` → `CampaignConfig`
- `PUT /api/campaigns/{campaign_id}` → обновляет `CampaignConfig` на лету без перезапуска сервера, возвращает обновлённый `CampaignConfig`.
- `POST /api/campaigns/{campaign_id}/sync-agent`
  - Компилирует 5 блоков кампании в конфиг ElevenLabs Conversational AI (промпт + `first_message` + встроенные инструменты `search_knowledge_base`, `upsert_offer_item` + все `campaign.actions`) и вызывает `POST /v1/convai/agents/create` (или `PATCH /v1/convai/agents/{elevenlabs_agent_id}`).
  - Ответ:
    ```json
    {
      "synced": true,
      "mode": "live",
      "elevenlabs_agent_id": "agent_xxx",
      "compiled_system_prompt": "...",
      "registered_tools": ["search_knowledge_base", "upsert_offer_item", "check_market_quotations", "reserve_elevator_slot"],
      "message": "Агент синхронизирован с ElevenLabs"
    }
    ```
    *(Если `ELEVENLABS_API_KEY` ещё не задан, не падает с 500, а возвращает HTTP 200 с `"synced": false, "mode": "dry_run"`, `compiled_system_prompt` и `registered_tools`, чтобы можно было проверить компиляцию Zero-Code ядра даже оффлайн!)*

### 4.3. Запуск WebRTC-сессии (Контур 1)
- `POST /api/webrtc/session`
  - Тело:
    ```json
    {
      "campaign_id": "agro-procurement-default",
      "supplier_name": "ООО «Агро-Юг»",
      "phone": "+79991234567",
      "auto_sync": true
    }
    ```
  - Действие: если `auto_sync` и ключ задан (а `elevenlabs_agent_id` ещё нет) — синхронизирует агента; запрашивает в ElevenLabs `GET /v1/convai/conversation/token?agent_id=...` (и `signed_url` через `/v1/convai/conversation/get-signed-url?agent_id=...`), создаёт сессию звонка `attempt_id`.
  - Ответ:
    ```json
    {
      "attempt_id": "att_123456",
      "campaign_id": "agro-procurement-default",
      "mode": "live",
      "elevenlabs_agent_id": "agent_xxx",
      "conversation_token": "eyJ...",
      "signed_url": "wss://api.elevenlabs.io/...",
      "client_tools": ["search_knowledge_base", "upsert_offer_item", "check_market_quotations", "reserve_elevator_slot"],
      "error": null
    }
    ```

### 4.4. Единый прокси инструментов (Live БЗ + внешние REST API с `idempotency_key` и `409 Conflict`)
- `POST /api/tools/execute`
  - Вызывается либо фронтендом из `clientTools` колбэка `@elevenlabs/client` во время WebRTC-звонка, либо серверным вебхуком ElevenLabs (`POST /api/webhooks/elevenlabs/tool/{tool_name}?attempt_id=...`).
  - Тело:
    ```json
    {
      "attempt_id": "att_123456",
      "campaign_id": "agro-procurement-default",
      "tool_name": "reserve_elevator_slot",
      "parameters": {
        "supplier_name": "ООО «Агро-Юг»",
        "crop": "Пшеница",
        "volume_tons": 40,
        "slot_time": "10:00"
      },
      "idempotency_key": "optional-explicit-key"
    }
    ```
  - Ответ (всегда HTTP 200 со структурированным результатом для агента, чтобы LLM могла прочитать `conflict` и предложить альтернативы!):
    ```json
    {
      "tool_call_id": "tc_01",
      "tool_name": "reserve_elevator_slot",
      "ok": false,
      "http_status": 409,
      "conflict": true,
      "idempotency_key": "idem_att_123456_reserve_elevator_slot_...",
      "deduplicated": false,
      "latency_ms": 42,
      "result": {
        "error": "Слот 10:00 уже занят другим поставщиком",
        "available_slots": ["14:00", "16:30", "18:00"],
        "instruction_for_agent": "Предложи собеседнику один из свободных слотов и повтори вызов после согласия. НЕ подтверждай бронь без booking_id."
      },
      "agent_text": "CONFLICT (409): Слот 10:00 уже занят. Свободные окна: 14:00, 16:30, 18:00. Согласуйте замену с собеседником."
    }
    ```
    *(Фронт возвращает в `@elevenlabs/client` строку `agent_text` или `JSON.stringify(result)`, а сам лог `tool_call_id` сразу отображает в панели инструментов и сохраняет на бэкенде в сессии `attempt_id`!)*

### 4.5. Завершение звонка и запуск Контура 2 (Post-Call `1:N` + Provenance + 4 оси)
- `POST /api/calls/{attempt_id}/complete`
  - Тело:
    ```json
    {
      "elevenlabs_conversation_id": null,
      "tech_status": "answered",
      "transcript": [
        { "role": "agent", "text": "Здравствуйте! Это Елена...", "timestamp_sec": 0.5 },
        { "role": "user", "text": "Добрый день, ООО Агро-Юг. Есть пшеница 40 тонн по 15 000 рублей с НДС, самовывоз. И ячмень 12 тонн по 12 500 без НДС, доставка.", "timestamp_sec": 4.2 }
      ]
    }
    ```
  - Ответ (`CallRecord`):
    ```json
    {
      "attempt_id": "att_123456",
      "campaign_id": "agro-procurement-default",
      "phone": "+79991234567",
      "created_at": "2026-12-17T23:30:00Z",
      "axes": {
        "tech_status": "answered",
        "funnel_stage": "Есть товар — узнаём цены",
        "next_action": "complete",
        "refusal_status": "active"
      },
      "refusal_reason": null,
      "callback_scheduled_at": null,
      "extracted_fields": {
        "supplier_name": "ООО «Агро-Юг»",
        "contact_name": null,
        "callback_at": null,
        "elevator_booking_id": null
      },
      "items": [
        {
          "item_id": "item_1",
          "crop": "Пшеница",
          "volume_tons": 40,
          "price_rub_per_ton": 15000,
          "vat_mode": "Включён",
          "quality": null,
          "delivery_terms": "Самовывоз"
        },
        {
          "item_id": "item_2",
          "crop": "Ячмень",
          "volume_tons": 12,
          "price_rub_per_ton": 12500,
          "vat_mode": "Без НДС",
          "quality": null,
          "delivery_terms": "Доставка"
        }
      ],
      "provenance": {
        "items[0].price_rub_per_ton": {
          "source_type": "transcript_quote",
          "quote": "Есть пшеница 40 тонн по 15 000 рублей с НДС, самовывоз.",
          "timestamp_sec": 4.2,
          "tool_call_id": null
        }
      },
      "transcript": [ ... ],
      "tool_calls": [ ... ]
    }
    ```
- `GET /api/calls` → список всех завершённых и активных `CallRecord[]` (от новых к старым).
- `GET /api/calls/{attempt_id}` → один `CallRecord`.
- `GET /api/refusals` → список карточек в **Базе отказов менеджера** (`refusal_status != "active"`, с телефоном, предприятием, причиной `Нецелевой` / `Не звоните`, транскриптом и `attempt_id`).
- `POST /api/calls/simulate`
  - Тело: `{ "scenario": "agro_multi_item_correction" | "slot_conflict_409" | "refusal_do_not_call" | "callback_evening", "campaign_id": "agro-procurement-default" }`
  - Прогоняет готовый реалистичный сценарий через `tool_executor` + `postcall_service` и возвращает готовый `CallRecord`, чтобы можно было в 1 клик проверить всю цепочку 1:N, исправление цены только одной культуры, `409 Conflict` и Базу отказов даже без микрофона!

### 4.6. Контакты CSV (E.164 дедупликация) и адаптер Voximplant RU SIP
- `POST /api/contacts/import-csv` (принимает JSON `{ "csv_text": "..." }` или multipart файл) → нормализует номера в E.164 (`8 (999) 111-22-33` → `+79991112233`), отбрасывает дубли и возвращает `{ "imported": [...], "duplicates_skipped": 1, "invalid_skipped": 0 }`.
- `GET /api/telephony/caller-ids` → список доступных номеров `CallerID` из адаптера Voximplant RU (или дефолтный из `VOXIMPLANT_CALLER_ID`).
- `POST /api/telephony/voximplant/dial` → запуск исходящего SIP-звонка через Voximplant HTTP API (`StartScenarios`) с передачей `attempt_id`, `to`, `caller_id` и `elevenlabs_agent_id`.
- `POST /api/webhooks/voximplant/call-event` → идемпотентный обработчик `onCallEvent` (по `event_id` + `attempt_id`, повторные вебхуки возвращают `"deduplicated": true` без создания дублей карточек!).
