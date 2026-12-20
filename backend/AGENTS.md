# backend/AGENTS.md — Правила и навигация бэкенда для ИИ-агентов

> Контрактно-модульный монолит FastAPI (`Python 3.11+`, `Pydantic v2`), спроектированный под параллельную (`//`) агентскую разработку без конфликтов слияния и перегрузки контекста. Все правила ниже механически проверяются в `scripts/check_architecture.py` и `tests/architecture/test_agentic_rules.py`.

## 1. Стандартная анатомия слайса (`app/modules/<slice>/`)

Каждый бизнес-модуль обязан иметь предсказуемую структуру файлов:

```text
app/modules/<slice>/
├── __init__.py       # ПУСТОЙ (0-5 строк, никаких реэкспортов, чтобы исключить скрытые циклы)
├── SLICE.md          # Паспорт слайса (20-45 строк): цель, слой, JSON-файлы, маршруты, зависимости
├── contracts.py      # DTO (Pydantic/TypedDict) и Protocol-порты; импортирует только stdlib/pydantic/kernel/чужие contracts
├── public.py         # ЕДИНСТВЕННАЯ точка входа для других модулей (обязателен явный __all__)
├── domain/           # Чистая бизнес-логика без IO (без fastapi, httpx, smtplib, os, repo, router)
│   └── <topic>.py    # Маленькие когезивные файлы по алгоритмам (<= 300 строк, функция <= 90 строк)
├── repo.py           # Опционально: типизированный репозиторий над kernel.json_store (только для своего JSON)
├── service.py        # Оркестрация use-case: связывает domain + repo + внешние клиенты + чужие .public
└── router.py         # Опционально: тонкий FastAPI APIRouter (<= 220 строк), делегирует в service через Depends
```

**Запрещённые имена файлов:** `utils.py`, `helpers.py`, `common.py`, `misc.py`, `shared.py`. Называй файл по конкретной роли (`ru_numbers.py`, `csv_parser.py`, `offer_upsert.py`).

## 2. Ациклический граф слоёв (5-Layer DAG) и владение данными

Импорты между слайсами идут **строго сверху вниз** (`layer(target) < layer(source)`, плюс явно перечисленные одноуровневые рёбра в `architecture.toml`):

| Слой | Слайсы | Разрешённые зависимости (`public`/`contracts`) | Эксклюзивные JSON-файлы |
| :---: | :--- | :--- | :--- |
| **L0** | `app/kernel` | Только stdlib / внешние пакеты (никаких импортов из `modules` или `bootstrap`) | `idempotency.json` (`kernel/idempotency.py`) |
| **L1** | `speech`, `campaigns`, `mock_external` | Только `app.kernel.*` | `campaigns` → `campaigns.json` |
| **L2** | `knowledge`, `contacts`, `calls`, `extraction`, `messaging` | `L0..L1` (+ ациклические L2: `extraction → calls`, `messaging → contacts`) | `contacts` → `contacts.json`; `calls` → `calls.json`, `refusals.json`; `messaging` → `messages.json`, `messaging_profiles.json` |
| **L3** | `voice`, `tools` | `L0..L2` | — |
| **L4** | `postcall`, `telephony` | `L0..L3` (+ ациклическое L4: `telephony → postcall`) | — |
| **L5** | `dialer`, `system`, `export`, `workspace` | `L0..L4` | `dialer` → `dialer_state.json`; `workspace` → `ui_workspace.json` |
| **Root** | `app/bootstrap`, `app/main.py` | Собирает `RuntimeContainer`, связывает порты/события и регистрирует все роутеры | **Только Оркестратор** |

## 3. Таблица решений «Куда класть X?»

| Задача | Точное место |
| :--- | :--- |
| Нормализация телефона E.164, русские ударения TTS, голосовой email/телефон | `app/modules/speech/domain/` |
| Схема 5 Zero-Code блоков кампании, сид «Агро-закупки», компиляция промпта/тулов | `app/modules/campaigns/` (`compiler/`) |
| Чанкинг Markdown/CSV/JSON и русский стемминг базы знаний | `app/modules/knowledge/domain/` |
| Импорт CSV контактов и E.164 дедупликация | `app/modules/contacts/` |
| Модели `CallRecord`/`RefusalRecord`, история касаний и `/api/refusals*` | `app/modules/calls/` |
| Post-Call разбор 1:N, антигаллюцинаторный `null`, Provenance, правила воронки | `app/modules/extraction/domain/` (+ `llm_extractor.py`) |
| Омниканальные досылы (SMTP, WhatsApp, Telegram Bot, Pyrogram) | `app/modules/messaging/` (`channels/`) |
| HTTP-клиент ElevenLabs ConvAI, синк агента, WebRTC токены, голоса, TTS preview | `app/modules/voice/` |
| Исполнение live-инструментов (`<= 3с`, `idempotency_key`, `409 Conflict`) | `app/modules/tools/` |
| Завершение звонка `complete_call`, WebRTC-сессии, 4 сценария `simulate` | `app/modules/postcall/` |
| Адаптер Voximplant RU SIP и вебхук `/api/webhooks/voximplant/call-event` | `app/modules/telephony/` |
| Автономный обзвон, рабочие окна, часовые пояса, ретраи, цикл 15с | `app/modules/dialer/` |
| Healthcheck и ротация API-ключей (`/api/health`, `/api/*/credentials`) | `app/modules/system/` |
| Сводка воронки и выгрузка CSV/JSON (`/api/funnel/summary`, `/api/export/*`) | `app/modules/export/` |
| BFF-мост фронтенда (`/api/workspace`, `/api/workspace/hydrate`) | `app/modules/workspace/` |

## 4. Запрещено → Правильная альтернатива (Коды ошибок линтера)

- **`ARCH001` (Нарушение слоёв / циклы):** импорт `L3` из `L2` запрещён → объяви `Protocol`-порт в `L2/contracts.py` и передай реализацию через DI в `bootstrap/`.
- **`ARCH002` (Глубокий импорт чужого слайса):** `from app.modules.contacts.repo import ContactsRepository` → `from app.modules.contacts.public import ...` (или `.contracts`). Никаких `import *` и скрытых ленивых межмодульных импортов внутри функций.
- **`ARCH003` (Грязный `domain/`):** импорт `fastapi`, `httpx`, `os`, `repo` в `domain/*.py` запрещён → передавай данные и текущее время (`now`) аргументами чистых функций.
- **`ARCH004` (Глобальное мутабельное состояние и блокировки):** модульные `asyncio.Lock()`, `threading.RLock()`, `global`, мутабельные синглтоны и `await` внутри `with lock:` запрещены → храни состояние в объектах сервисов, создаваемых в `RuntimeContainer`.
- **`ARCH005` (Превышение бюджета строк):** файл `> 300` строк (`router.py > 220`), функция `> 90` строк → разбей по смысловым этапам обработки.
- **`ARCH006` (Анатомия и JSON-владение):** у каждого слайса есть `SLICE.md`, `contracts.py`, `public.py` с `__all__` и пустой `__init__.py`; обращаться к чужому `<file>.json` напрямую запрещено.

## 5. Изоляция тестов и самопроверка агента

1. В тестах слайса создавай изолированное хранилище на `tmp_path` (`JsonStore(tmp_path)`) или вызывай `create_app(runtime_dir=tmp_path / "runtime", env_path=tmp_path / ".env")` — **никогда** не пиши в `backend/data/runtime/`.
2. При параллельной работе с другими агентами запускай команды без блокировки `uv` и общего кэша pytest:
   ```bash
   .venv/bin/python scripts/check_architecture.py --slice <slice>
   .venv/bin/pytest -o cache_dir=/tmp/pytest-<slice> tests/modules/<slice> -q
   ```
3. Файлы **только для Оркестратора** (воркерам редактировать запрещено): `app/main.py`, `app/bootstrap/**`, `app/kernel/**`, `architecture.toml`, `scripts/**`, `tests/architecture/**`, `tests/contracts/**`.
