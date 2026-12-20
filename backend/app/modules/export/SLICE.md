# Слайс `export` (L5) — сводка воронки и экспорт 1:N и отказов

## Цель

Сбор сводки воронки Kanban с плоской матрицей позиций 1:N и выгрузка
предложений/отказов в CSV (UTF-8 BOM для Excel) и JSON без логики в HTTP-слое.

## Слой и зависимости

- Слой: **L5**.
- Импорты: stdlib, `fastapi`, `pydantic`, `app.kernel.*`,
  `app.modules.campaigns.public` (`CampaignConfig`, `CampaignsService`),
  `app.modules.calls.public` (`CallRecord`, `CallsService`, `RefusalRecord`).
- Запрещены `app.storage`, `app.routers.*`, `app.services.*`,
  `app.bootstrap` и прямые межмодульные глубокие импорты.
- Публичный фасад: `public.py`.

## Владение JSON

- JSON-файлы: **отсутствуют**. Слайс только читает данные через
  `CampaignsService` и `CallsService`.
- Сетевые вызовы и внешние сервисы: **отсутствуют**.

## Маршруты

- `GET /api/funnel/summary` — стадии Kanban, карточки, плоская таблица 1:N, счётчики.
- `GET /api/export/offers.csv` / `offers.json` — выгрузка предложений 1:N.
- `GET /api/export/refusals.csv` — выгрузка отказов (13 колонок) в CSV.
- `GET /api/export/refusals.json` — выгрузка карточек отказов в JSON.

## Структура

- `contracts.py` — типы сводки воронки и колонки выгрузки отказов.
- `domain/projections.py` — чистые функции плоской матрицы, сводки и CSV.
- `service.py` — `ExportService`; `router.py` — тонкие FastAPI-обработчики.
