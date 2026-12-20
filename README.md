<img src="assets/icon.svg" width="64" height="64" alt="">

# zvonilka_zerna_XXX — Ультра-универсальное ядро голосовых ИИ-менеджеров

Рабочий скелет 2-контурной Zero-Code платформы автономных голосовых ИИ-менеджеров по [ТЗ хакатона 72ч](./docs/TZ.md):
- **Контур 1 (Real-Time в звонке):** **ElevenLabs Conversational AI** (`language: "ru"`, `eleven_flash_v2_5`, WebRTC `P90 ≤ 2 с`, `barge-in ≤ 500 мс`) + локальный прокси инструментов без `ngrok` (`search_knowledge_base`, `upsert_offer_item`, внешние REST API с таймаутом `≤ 3 с`, `idempotency_key` и обработкой `409 Conflict`).
- **Контур 2 (Post-Call разбор):** извлечение полей `1:1` и повторяемых таблиц `1:N` (`item_id`, точечная правка цены одной культуры без перезаписи остальных), строгий антигаллюцинаторный `null`, реестр доказательств **Provenance** (точные цитаты с таймкодом + `tool_call_id`), **4 независимые оси результата** и **База отказов менеджера**.
- **Российская телефония (SIP / ОАТС) и своя АТС Asterisk:** адаптер под **Voximplant RU (`voximplant.ru`)** ([`voximplant/voxengine_elevenlabs_bridge.js`](./voximplant/voxengine_elevenlabs_bridge.js)) **и** адаптер собственной телефонии на базе **[Asterisk](https://www.asterisk.org/) (ARI / PJSIP)** ([`asterisk/ari_elevenlabs_bridge.js`](./asterisk/ari_elevenlabs_bridge.js), [`asterisk/README.md`](./asterisk/README.md)) — позволяет подключить свой SIP-телефон, смартфон-софтфон, GSM-шлюз со своей SIM-картой или SIP-транк и звонить с него.

---

## Быстрый старт (локальный тест по WebRTC)

### Вариант 1: Одной командой
```bash
./dev.sh
```
Откройте в браузере **http://127.0.0.1:5173**.

### Вариант 2: В двух терминалах
```bash
# Терминал 1 — Бэкенд (FastAPI + uv, порт 8000)
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Терминал 2 — Браузерный WebRTC-стенд (Vite + React + @elevenlabs/client, порт 5173)
cd web
npm run dev
```

### Как протестировать живой голос по WebRTC
1. Откройте **http://127.0.0.1:5173**.
2. В верхней панели нажмите **«🔑 Ключи API»**, вставьте ваш `ELEVENLABS_API_KEY` (опционально `voice_id` русского голоса и модель LLM, по умолчанию `gemini-2.0-flash`) и нажмите **Сохранить**.
3. Нажмите **«🔄 Синхронизировать Zero-Code → ElevenLabs Agent»** — наш бэкенд сам скомпилирует 5 Zero-Code блоков кампании «Агро-закупки» и создаст/обновит агента через REST API ElevenLabs.
4. Нажмите **«📞 Позвонить боту по WebRTC»**, разрешите доступ к микрофону и поговорите с ботом (попробуйте перебить его на полуслове, спросить закупочную цену пшеницы из БЗ, назвать 2 культуры и попросить забронировать занятый слот `10:00`, чтобы увидеть живую отработку `409 Conflict`!).
5. Без микрофона и без ключа всю цепочку Контура 1 + Контура 2 можно мгновенно проверить кнопками **«⚡ 1-клик симуляция диалогов»**.

---

## Структура проекта (Agent-First Modular Monolith)

- [`AGENTS.md`](./AGENTS.md) и [`backend/AGENTS.md`](./backend/AGENTS.md) — быстрые навигационные карты и железные правила для ИИ-агентов.
- [`docs/AGENTIC_METHODOLOGY.md`](./docs/AGENTIC_METHODOLOGY.md) — методология агентской и параллельной (`//`) разработки (контрактные вертикальные слайсы, `WP`-спецификации, AST-гардрейлы `ARCH001–ARCH006`).
- [`docs/TZ.md`](./docs/TZ.md) — полный текст ТЗ хакатона.
- [`docs/ARCHITECTURE_CONTRACT.md`](./docs/ARCHITECTURE_CONTRACT.md) — единый внешний контракт REST API (49 путей / 57 операций), 5 Zero-Code блоков и 4 осей результата.
- [`backend/`](./backend/) — FastAPI ядро (`uv` + `Pydantic v2` + `httpx` + `phonenumbers`), разделённое на инфраструктурное ядро `app/kernel/`, DI-сборщик `app/bootstrap/` и **16 независимых вертикальных слайсов** `app/modules/<slice>/` (`<= 300` строк на файл):
  - **L1:** `speech` (E.164, русские ударения TTS, голосовой ввод контактов), `campaigns` (5 Zero-Code блоков, сид «Агро-закупки», компилятор промпта/тулов, `campaigns.json`), `mock_external` (котировки и слоты элеватора с `409 Conflict`).
  - **L2:** `knowledge` (чанкинг Markdown/CSV/JSON и русский стемминг БЗ), `contacts` (импорт CSV с E.164 дедупликацией, `contacts.json`), `calls` (`calls.json`, `refusals.json`, контекст касаний, `/api/refusals*`), `extraction` (чистый Post-Call NLP `1:N`, антигаллюцинаторный `null`, Provenance, 4 оси и правила воронки), `messaging` (SMTP/Resend/WhatsApp/Telegram/Pyrogram, `messages.json`, `messaging_profiles.json`).
  - **L3:** `voice` (ElevenLabs ConvAI HTTP, синк агента, WebRTC токены, голоса, квота, TTS preview), `tools` (прокси инструментов `<= 3 с`, `idempotency_key`, `409 Conflict`, HTTP-тестер).
  - **L4:** `postcall` (WebRTC-сессии, оркестрация Контура 2 `complete_call`, внешний вебхук и 4 сценария симуляции), `telephony` (адаптер Voximplant RU SIP и идемпотентный `call-event`).
  - **L5:** `dialer` (автономный обзвон, рабочие окна и `dialer_state.json`), `system` (`health` и ротация API-ключей), `export` (сводка воронки и выгрузка `1:N` / отказов в CSV и JSON), `workspace` (BFF-мост фронтенда `/api/workspace`, `ui_workspace.json`).
- [`web/`](./web/) — модульный WebRTC-стенд (`<WebRtcCallBench />`, `<PostCallResultCard />`, `<CampaignZeroCodeDrawer />`), готовый к встраиванию в основные 4 экрана платформы.
- [`voximplant/`](./voximplant/) — сценарий VoxEngine (`Modules.ElevenLabs`) и инструкция подключения российского SIP-номера.
- [`asterisk/`](./asterisk/) — комплект развёртывания собственной АТС Asterisk (`docker-compose.yml`, примеры `pjsip.conf`/`extensions.conf`/`ari.conf`/`http.conf`, ARI↔ElevenLabs мост `ari_elevenlabs_bridge.js` и инструкция подключения своего телефона).

## Тесты, архитектурный контроль и проверка сборки

```bash
# Архитектурный AST-линтер (ARCH001–ARCH006) + контрактные, модульные и интеграционные тесты бэкенда
cd backend && .venv/bin/python scripts/check_architecture.py
cd backend && uv run pytest -v

# Фронтенд типизация и production-сборка + проверка сценариев VoxEngine и Asterisk ARI
cd web && npm run build
node --check voximplant/voxengine_elevenlabs_bridge.js
node --check asterisk/ari_elevenlabs_bridge.js
```
