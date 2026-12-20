# AGENTS.md — Навигационная карта репозитория (`zvonilka-zerna-xxx`)

> Читай этот файл первым. Цель: за `< 60` секунд понять устройство репо, границы владения и команды проверки без загрузки лишнего контекста.

## 1. Карта репозитория

| Контур | Путь | Стек и зона ответственности |
| :--- | :--- | :--- |
| **Голосовое ядро (Backend)** | `backend/` | Python 3.11+, `uv`, FastAPI, Pydantic v2, модульный монолит из 16 вертикальных слайсов (`app/kernel/`, `app/bootstrap/`, `app/modules/<slice>/`), JSON-хранилище `backend/data/runtime/*.json`, порт `8000`. |
| **Веб-стенд и 4 экрана UI** | `web/` | Vite + React 19 + TypeScript + `@elevenlabs/client`, WebRTC-звонок, Zero-Code конструктор, порт `5173` (прокси `/api` и `/mock-external` → `:8000`). |
| **Мост телефонии SIP RU** | `voximplant/` | Сценарий VoxEngine `voxengine_elevenlabs_bridge.js` (`Modules.ElevenLabs` + вебхуки `/api/tools/execute` и `/api/webhooks/voximplant/call-event`). |
| **Контракты и методология** | `docs/` | `docs/AGENTIC_METHODOLOGY.md` (методология `//` агентской разработки), `docs/ARCHITECTURE_CONTRACT.md` (внешний REST/JSON контракт), `docs/TZ.md` (предметное ТЗ). |

## 2. Куда идти дальше (Маршрутизатор контекста)

- Работаешь в `backend/` → **обязательно прочитай [`backend/AGENTS.md`](./backend/AGENTS.md)**, затем `backend/app/modules/<slice>/SLICE.md` своего слайса и `contracts.py` / `public.py` зависимых слайсов.
- Проектируешь волну параллельных (`//`) задач или выдаёшь спецификацию (`WP-*`) сабагентам → читай [`docs/AGENTIC_METHODOLOGY.md`](./docs/AGENTIC_METHODOLOGY.md).
- Сверяешь внешний HTTP/JSON контракт для `web/` или `voximplant/` → читай [`docs/ARCHITECTURE_CONTRACT.md`](./docs/ARCHITECTURE_CONTRACT.md) и `backend/tests/contracts/openapi.baseline.json`.

## 3. Железные правила для всех агентов (Non-Negotiables)

1. **Эксклюзивная зона записи (`allowed_paths`):** параллельный агент редактирует **только** файлы своего слайса (`backend/app/modules/<slice>/**` и `backend/tests/modules/<slice>/**`). Общие файлы (`bootstrap/`, `kernel/`, `main.py`, `architecture.toml`, `tests/contracts/`) принадлежат только Оркестратору.
2. **Единый публичный вход слайса:** межмодульные импорты разрешены **только** из `app.modules.<other>.public` или `app.modules.<other>.contracts` строго сверху вниз по DAG слоёв (`backend/architecture.toml`).
3. **Лимит размера файлов:** максимум **300 физических строк** на любой `.py` файл (`<= 220` строк для `router.py`, `<= 90` строк на функцию). Никаких `utils.py`, `helpers.py`, `common.py` и глобальных мутабельных синглтонов.
4. **Неприкосновенность внешних контрактов:** все **49 путей OpenAPI (57 HTTP-операций)** + скрытый `/v1/models` и формат **9 JSON-файлов** `backend/data/runtime/*.json` заморожены контрактными тестами. Тестам запрещено писать в реальный `backend/data/runtime/`.

## 4. Золотые команды верификации

```bash
# 1. Быстрая проверка одного слайса (безопасна при параллельном запуске // агентов без блокировки uv)
cd backend && .venv/bin/python scripts/check_architecture.py --slice <slice>
cd backend && .venv/bin/pytest -o cache_dir=/tmp/pytest-<slice> tests/modules/<slice> -q

# 2. Полная проверка архитектурных правил, заморозки OpenAPI и всех тестов бэкенда
cd backend && .venv/bin/python scripts/check_architecture.py
cd backend && uv run pytest tests/architecture tests/contracts -q
cd backend && uv run pytest -q

# 3. Проверка совместимости фронтенда и сценария Voximplant
cd web && npm run build
node --check voximplant/voxengine_elevenlabs_bridge.js
```
