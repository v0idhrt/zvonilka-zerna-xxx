# Слайс `messaging` (L2)

## Цель
Омниканальные досылы (follow-up) по каналам email, WhatsApp и Telegram:
нормализация голосовых контактов, резолв профиля менеджера с фолбэком на
глобальные настройки, отправка через Resend/SMTP, Green-API/Cloud API/Wazzup/
webhook, Pyrogram MTProto/Wazzup/Bot API и очередь outbox без credentials.

## Слой и зависимости
- Слой: **L2**.
- Зависимости: `app.kernel.*` (JsonStore, SettingsManager, RuntimeSettings,
  utc_now_iso), `app.modules.speech.public` (голосовая нормализация телефона/
  email), `app.modules.campaigns.public` (CampaignRepository), `app.modules.contacts.public`.
- Публичный фасад: `public.py` (явный `__all__` с моделями, репозиторием, сервисом и роутером).

## Состояние и JSON-файлы
- Эксклюзивно владеет `messages.json` и `messaging_profiles.json` через
  `MessagingRepository` поверх `JsonStore`/`JsonCollection`.
- Секреты профилей (session string, токены, пароли) никогда не отдаются в
  публичных ответах и сохраняются при пустом поле на обновлении.

## Маршруты (`/api/messaging`, 6 путей / 8 операций)
- `GET /api/messaging/status` — статус каналов, профилей и статистика outbox.
- `GET /api/messaging/profiles`, `POST /api/messaging/profiles` — список и создание.
- `PUT /api/messaging/profiles/{profile_id}`, `DELETE /api/messaging/profiles/{profile_id}`.
- `GET /api/messaging/messages` — история сообщений с фильтрами.
- `POST /api/messaging/send` — ручная отправка/постановка в очередь.
- `POST /api/messaging/retry/{message_id}` — повтор очереди/ошибки без дубля.

## Структура
- `contracts.py` — DTO сообщений и профилей мессенджеров, словарь `CHANNEL_LABELS_RU`.
- `domain/credentials.py` — чистый резолв credentials, публичный профиль, статус каналов.
- `repo.py` — типизированный репозиторий над `messages.json` и `messaging_profiles.json`.
- `channels/` — отправители `email_sender.py`, `whatsapp_sender.py`, `telegram_sender.py`.
- `service.py` — оркестрация отправки, ретраев и CRUD профилей.
- `router.py` — тонкие FastAPI-обработчики через `Depends`.
