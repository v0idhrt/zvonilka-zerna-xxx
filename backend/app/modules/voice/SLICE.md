# Слайс `voice` (L3)

## Цель
Интеграция с ElevenLabs Conversational AI: HTTP-клиент с диагностикой 302 geo-redirect,
сборка payload и синхронизация Zero-Code агента, идемпотентный синк словаря ударений,
выдача WebRTC-учётных данных с preflight-проверкой квоты (`remaining <= 150`),
проксирование аудио (с защитой от 0-секундных записей) и транскрипта, а также TTS preview.

## Слой и зависимости
- Слой: **L3** (внешняя интеграция голоса).
- Разрешённые импорты: `app.kernel.*` (`SettingsManager`, `DEFAULT_FALLBACK_VOICE_ID`),
  `app.modules.campaigns.public` (`AgentSyncPort`, `CampaignConfig`, `SyncAgentResponse`,
  `build_asr_keywords`, `compile_elevenlabs_tools`, `compile_system_prompt`, `resolve_reasoning_effort`),
  `app.modules.speech.public` (`build_pronunciation_rules`, `rules_fingerprint`, `supports_acute_stress_marks`),
  stdlib, `fastapi`, `httpx`, `pydantic`.
- Собственных JSON-файлов не имеет; кеш словаря произношения хранится на экземпляре сервиса.
- Публичный фасад: `public.py` (`ELEVENLABS_API_BASE`, `TTSPreview`, `WebRTCCredentialsResult`,
  `build_elevenlabs_agent_payload`, `parse_elevenlabs_json`, `VoiceService`, `router`).

## Реализуемые порты
- `VoiceService` реализует `AgentSyncPort` (`sync_campaign_agent`) для L1 `campaigns`.
- Предоставляет `fetch_webrtc_credentials`, `fetch_audio` и `fetch_transcript` для L4 `postcall`.

## Маршруты (`/api`, 3 HTTP-операции)
- `GET /api/voices` (`get_available_voices`) — список доступных голосов (русские сверху).
- `GET /api/elevenlabs/quota` (`get_elevenlabs_quota`) — статус конфигурации и квота кредитов.
- `POST /api/tts/preview` (`tts_preview`) — синтез короткого MP3-превью с кешируемым словарём ударений.

## Структура
- `contracts.py` — константы ElevenLabs, `TTSPreview`, `WebRTCCredentialsResult`.
- `domain/payload_builder.py` — чистая сборка ConvAI payload агента.
- `client.py` — `parse_elevenlabs_json`, квота, список голосов и авто-резолв `voice_id`.
- `pronunciation_sync.py` — `PronunciationDictionarySync` с экземплярным кешем.
- `conversations.py` — WebRTC-токены/signed URL, прокси аудио с 0s-гардом, транскрипт.
- `service.py` — оркестрация `VoiceService` с инъекцией `http_client_factory`.
- `router.py` — тонкий FastAPI `APIRouter` через `Depends`.
