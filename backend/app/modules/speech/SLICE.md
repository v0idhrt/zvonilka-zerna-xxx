# Слайс `speech` — речь, телефоны и произношение

## Назначение

Чистая предметная логика речевой подготовки данных для звонков и досылов:
- нормализация телефонных номеров в формат E.164 (российские `8...`, `7...`, международные);
- русские ударения и правила произношения для ElevenLabs TTS (словарь алиасов, стресс-лексиконы, ФИО поставщиков, приветствие);
- форматирование культуры для предложного падежа в речи;
- распознавание голосового ввода контактов: телефон прописью, email, Telegram-username.

## Слой и зависимости

- Слой: **L1** (фундаментальный, без зависимостей от других модулей).
- Импорты: только стандартная библиотека Python, `phonenumbers` и `app.kernel.*`.
- Запрещены `fastapi`, `httpx`, `app.services.*`, `app.config`, `app.storage` и любые IO-операции.
- HTTP-синхронизация словаря с ElevenLabs (`ensure_pronunciation_dictionary`) относится к слайсу `voice` (L3), не к `speech`.

## Публичный API (`public.py`)

- `ACUTE` — комбинируемый знак ударения U+0301.
- `normalize_phone_e164(raw_phone, default_region="RU") -> str | None`.
- `supports_acute_stress_marks(tts_model) -> bool`.
- `format_crop_for_speech_prepositional(crop, *, with_stress=True) -> str`.
- `build_pronunciation_rules(*, use_stress_marks=True) -> list[dict]`.
- `rules_fingerprint(rules) -> str`.
- `normalize_supplier_for_speech(raw_name, *, with_stress=True, stress_override=None) -> str`.
- `build_supplier_greeting_tts(raw_name, *, with_stress=True, stress_override=None) -> str`.
- `spoken_words_to_phone_digits(raw) -> str`.
- `normalize_spoken_email(raw) -> str | None`.
- `normalize_spoken_recipient(channel, raw_recipient, fallback_call_phone=None) -> tuple[str | None, str | None]`.

## Данные и внешние зависимости

- JSON-файлы: **отсутствуют** (слайс не владеет состоянием и не использует `kernel.json_store`).
- Сетевые вызовы и внешние сервисы: **отсутствуют**.
- Доменные модули (`domain/*.py`) — чистые детерминированные функции и константы.
