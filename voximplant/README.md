# Адаптер российской ОАТС / SIP: Voximplant RU + ElevenLabs Agents

Модуль соединяет российские телефонные номера и внешние SIP-транки ОАТС (Манго Телеком, МТС Exolve, МегаФон ВАТС, Ростелеком, Билайн) с голосовым ядром ElevenLabs Conversational AI через нативный модуль `Modules.ElevenLabs` в облаке `voximplant.ru`.

## Что делает сценарий `voxengine_elevenlabs_bridge.js`

1. **Исходящий вызов RU SIP / PSTN:** читает `VoxEngine.customData()` от бэкенда (`POST /api/telephony/voximplant/dial`) и вызывает `VoxEngine.callSIP(...)` либо `VoxEngine.callPSTN(to, caller_id)`.
2. **Полнодуплексный аудиомост:** создаёт клиент `ElevenLabs.createAgentsClient` и соединяет потоки через `VoxEngine.sendMediaBetween(outboundCall, agentsClient)`.
3. **Мгновенный Barge-in (`≤ 500 мс`):** при событии `ElevenLabs.AgentsEvents.Interruption` сбрасывает буфер синтеза `agentsClient.clearMediaBuffer()`.
4. **Проксирование инструментов Контура 1:** перехватывает `ElevenLabs.AgentsEvents.ClientToolCall`, отправляет запрос на `/api/tools/execute` (live-поиск БЗ, `1:N` `upsert_offer_item`, внешние REST-действия с `idempotency_key` и `409 Conflict`) и возвращает ответ через `agentsClient.clientToolResult(...)`.
5. **Таймер тишины / автоответчика:** при отсутствии реплик дольше `silence_hangup_seconds` (по умолчанию `8 с`) завершает звонок и отправляет статус `silence_timeout` для автоповтора.
6. **Идемпотентные вебхуки `onCallEvent`:** отправляет события `ringing`, `answered`, `busy`, `no_answer`, `rejected`, `failed`, `completed` с детерминированным `event_id` (`evt_<attempt_id>_<event_type>`) на `POST /api/webhooks/voximplant/call-event`.

## Настройка в панели Voximplant RU

1. Войдите в панель [Voximplant](https://manage.voximplant.com/) (аккаунт региона РФ).
2. Создайте приложение (например, `agro-voice-ai`) и запомните `VOXIMPLANT_APPLICATION_ID`.
3. В разделе **Сценарии (Scenarios)** создайте сценарий `elevenlabs_bridge` и вставьте код из [`voxengine_elevenlabs_bridge.js`](./voxengine_elevenlabs_bridge.js).
4. В разделе **Секреты (Secrets)** добавьте `ELEVENLABS_API_KEY`.
5. В разделе **Роутинг (Routing / Rules)** создайте правило `outbound_ai_rule` (`Pattern: .*`), привяжите сценарий `elevenlabs_bridge` и скопируйте `VOXIMPLANT_RULE_ID`.
6. Арендуйте российский номер (`+7...`) или подключите внешний SIP-транк вашей ОАТС и укажите его в `VOXIMPLANT_CALLER_ID`.
7. Заполните переменные в `backend/.env` (или через `POST /api/settings/credentials`):
   ```env
   VOXIMPLANT_ACCOUNT_ID=...
   VOXIMPLANT_API_KEY=...
   VOXIMPLANT_APPLICATION_ID=...
   VOXIMPLANT_RULE_ID=...
   VOXIMPLANT_CALLER_ID=+74950000000
   PUBLIC_WEBHOOK_BASE_URL=https://your-public-host.example
   ```

> Для локальной демонстрации и отладки без подключения платного SIP-номера весь голосовой контур, `barge-in` и `clientTools` работают напрямую из браузера по WebRTC (`POST /api/webrtc/session`), а адаптер Voximplant автоматически работает в безопасном `dry_run` режиме.
