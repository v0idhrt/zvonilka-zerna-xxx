# Слайс `mock_external` (L1)

## Цель
Имитация внешних сервисов для локального стенда и автономных тестов:
котировки закупки зерна по культурам и бронирование слотов приёмки на элеваторе
с обработкой конфликта занятого слота (`409 Conflict`).

## Слой и зависимости
- Слой: **L1** (фундаментальный слайс, зависит только от `app.kernel.*` и stdlib/`fastapi`/`pydantic`).
- Межмодульных импортов из других слайсов нет.
- Публичный фасад: `public.py` (`ElevatorReserveRequest`, `MockExternalService`, `router`).

## Маршруты
- `GET /mock-external/quotations` — котировки по `crop` и опциональная задержка `simulate_slow_ms`.
- `POST /mock-external/elevator-slots/reserve` — бронирование слота `slot_time`
  с `Idempotency-Key`, `simulate_conflict`, `simulate_slow_ms`; занятый слот возвращает `409`.

## Состояние и JSON-файлы
- Собственных JSON-файлов в `backend/data/runtime/` нет.
- Занятые слоты и идемпотентные ответы хранятся в экземпляре `MockExternalService`
  (подключается через `app.state.container.mock_external`), без глобального состояния.
- `MockExternalService.reset()` возвращает набор занятых слотов к исходному (`10:00` занят).

## Структура
- `contracts.py` — Pydantic-модель запроса бронирования.
- `domain/catalog.py` — неизменяемый каталог котировок и чистый поиск по культуре.
- `service.py` — сценарии котировок и бронирования с экземплярным состоянием.
- `router.py` — тонкие FastAPI-обработчики, делегирующие в сервис через `Depends`.
