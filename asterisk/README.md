# Своя АТС Asterisk + ARI↔ElevenLabs мост для Zvonilka

Комплект позволяет поднять **собственную телефонию на Asterisk** и подключить к голосовому ядру Zvonilka свой телефон, свою SIM-карту (через GSM-SIP шлюз) или внешний российский SIP-транк — без облачной ОАТС.

Мост [`ari_elevenlabs_bridge.js`](./ari_elevenlabs_bridge.js) написан на Node.js 22+ **без единой npm-зависимости** (встроенные `WebSocket`, `fetch`, `dgram`): он слушает Asterisk ARI, поднимает микширующий бридж с ExternalMedia (RTP `ulaw` 8 кГц) и соединяет звонок с ElevenLabs Conversational AI.

## Архитектура

```text
+---------------------------+        SIP (UDP 5060)        +-------------------------------------+
|  Свой телефон / софтфон   |<---------------------------->|  Asterisk 22 (PJSIP + ARI + Stasis) |
|  (Linphone / Zoiper /     |                               |  [100]  = софтфон                   |
|   MicroSIP, номер 100)    |                               |  [gsm-gateway]  = GSM-шлюз (SIM)    |
+---------------------------+                               |  [sip-trunk]    = Zadarma/Манго/РТК |
+---------------------------+        SIP (UDP 5060)        |                                     |
|  GSM-SIP шлюз (GoIP)      |<---------------------------->|  Контексты: from-my-phone,          |
|  со своей SIM-картой      |                               |  zvonilka-outbound, from-sip-trunk  |
+---------------------------+                               |  Stasis-приложение: zvonilka-ai     |
+---------------------------+        SIP (UDP 5060)        |  HTTP/ARI: :8088 (пользователь      |
|  Внешний SIP-транк        |<---------------------------->|  zvonilka)                          |
|  (Zadarma / Манго / РТК)  |                               +------------------+------------------+
+---------------------------+                                                  |
                                                                    ARI WebSocket (/ari/events)
                                                                    REST ARI (originate, bridge,
                                                                    ExternalMedia, hangup)
                                                                               |
                                                                               v
                                                   +-------------------------------------------+
                                                   |  asterisk/ari_elevenlabs_bridge.js        |
                                                   |  • StasisStart / ChannelStateChange /     |
                                                   |    ChannelDestroyed                       |
                                                   |  • микширующий bridge + ExternalMedia RTP |
                                                   |  • G.711 ulaw 8k <-> PCM16 16k            |
                                                   |  • barge-in, client_tool_call, таймер     |
                                                   |    тишины, транскрипт                     |
                                                   +-----------------+-------------------------+
                                                                     |                  |
                                            WSS ElevenLabs ConvAI    |                  | HTTP webhooks
                                            (dynamic_variables,      |                  | и live-инструменты
                                             tool_call, аудио)       v                  v
                                                   +-------------------------+  +-----------------------------+
                                                   |  ElevenLabs Agents      |  |  Бэкенд Zvonilka (FastAPI)  |
                                                   |  (ASR + LLM + TTS)      |  |  :8000                      |
                                                   +-------------------------+  |  /api/webhooks/asterisk/... |
                                                                                |  /api/tools/execute         |
                                                                                |  /api/telephony/asterisk/*  |
                                                                                +-----------------------------+
```

Аудиопоток звонка идёт через мост: Asterisk ↔ ExternalMedia RTP (`ulaw`, 8 кГц) ↔ мост (перекодирование ulaw ↔ PCM16) ↔ WebSocket ElevenLabs. Сам бэкенд Zvonilka только инициирует/завершает вызовы через ARI, передаёт переменные канала `ZVONILKA_*` и принимает идемпотентные вебхуки о событиях звонка.

## Состав каталога `asterisk/`

| Файл | Назначение |
| :--- | :--- |
| `ari_elevenlabs_bridge.js` | ARI↔ElevenLabs мост (Node.js 22+, без зависимостей) |
| `pjsip.conf.example` | Транспорт + 4 сценария PJSIP: телефон `100`, GSM-шлюз, SIP-транк, опционально прямой SIP-транк ElevenLabs |
| `extensions.conf.example` | Контексты `from-my-phone`, `zvonilka-outbound`, `from-gsm-gateway`, `from-sip-trunk`; тестовый номер `777` → `Stasis(zvonilka-ai)` |
| `ari.conf.example` | ARI-пользователь `zvonilka` (порт и HTTP — в `http.conf`) |
| `http.conf.example` | Встроенный HTTP-сервер Asterisk/ARI на `8088/tcp` |
| `docker-compose.yml` | Контейнеры `asterisk` + `ari-bridge` (сеть хоста, порты 5060/udp, 8088/tcp, 10000-10100/udp, 12000+/udp) |
| `README.md` | Эта инструкция |

## Требования

- Linux-сервер (VPS) с Docker и **Docker Compose v2.23+** (нужен для инлайн-конфига `rtp.conf` в `docker-compose.yml`; на старых версиях создайте `config/rtp.conf` вручную — см. ниже).
- Node.js 22+ — только если запускаете мост вне Docker (`node asterisk/ari_elevenlabs_bridge.js`).
- Запущенный бэкенд Zvonilka на порту `8000` (локально или по сети, доступной мосту).
- Открытые на хосте порты (для `network_mode: host`):
  - `5060/udp` — SIP (телефон, GSM-шлюз, SIP-транк);
  - `8088/tcp` — ARI/HTTP (по возможности закройте файрволом для внешнего мира);
  - `10000-10100/udp` — RTP-медиа PJSIP (диапазон задан в `configs` → `rtp.conf`);
  - `12000-12199/udp` — UDP-сокеты ExternalMedia моста (базовый порт `12000`, далее `+1` на каждый параллельный звонок);
  - `8000/tcp` — бэкенд Zvonilka (если он на этом же хосте, наружу открывать не обязательно).

> **Почему `network_mode: host`?** Для SIP/RTP это самый предсказуемый режим: Asterisk и мост работают в сети хоста, SDP содержит корректный адрес, ARI и ExternalMedia доступны по `127.0.0.1`, а мост может обращаться к бэкенду на `127.0.0.1:8000`. На Linux это работает «из коробки».

## Быстрый старт с Docker

### 1. Скопируйте примеры конфигов

```bash
cd asterisk
mkdir -p config
cp pjsip.conf.example config/pjsip.conf
cp extensions.conf.example config/extensions.conf
cp ari.conf.example config/ari.conf
cp http.conf.example config/http.conf
```

> Конфиги монтируются в `/etc/asterisk` пофайлово, чтобы сохранить штатные `modules.conf`, `asterisk.conf`, `logger.conf` из Docker-образа Asterisk. Если вы предпочитаете монтировать весь каталог `./config:/etc/asterisk`, скопируйте туда и остальные файлы из образа `andrius/asterisk:22`.

### 2. Задайте пароли и доступы

1. **`config/ari.conf`** — замените `password = change-me-ari-password` в секции `[zvonilka]` на свой надёжный пароль.
2. **`config/pjsip.conf`** — замените пароль софтфона `100` (`change-me-100-password`), при необходимости настройте GSM-шлюз `[gsm-gateway]` и SIP-транк `[sip-trunk]` (подробнее ниже).
3. **`config/extensions.conf`** — укажите `ZVONILKA_TEST_AGENT_ID=agent_...` (ID вашего агента ElevenLabs) для тестового звонка с телефона на номер `777`. При желании укажите `ZVONILKA_BACKEND_BASE_URL` (по умолчанию `http://127.0.0.1:8000`).

### 3. Создайте `asterisk/.env`

Docker Compose автоматически читает `.env` из каталога `asterisk/` и подставляет значения в `docker-compose.yml`:

```env
# ElevenLabs
ELEVENLABS_API_KEY=sk_...
# Необязательно: agent_id по умолчанию для тестовых звонков без ZVONILKA_ELEVENLABS_AGENT_ID
ELEVENLABS_AGENT_ID=

# ARI (должен совпадать с config/ari.conf -> [zvonilka])
ASTERISK_ARI_USERNAME=zvonilka
ASTERISK_ARI_PASSWORD=замените-на-свой-пароль-из-ari.conf
ASTERISK_STASIS_APP=zvonilka-ai

# Бэкенд Zvonilka (доступен мосту; при network_mode: host это localhost)
BACKEND_BASE_URL=http://127.0.0.1:8000

# ExternalMedia RTP
EXTERNAL_MEDIA_HOST=127.0.0.1
EXTERNAL_MEDIA_PORT=12000

TZ=Europe/Moscow
```

### 4. Запустите контейнеры

```bash
docker compose up -d
docker compose ps
docker compose logs -f asterisk ari-bridge
```

Проверка, что Asterisk и ARI поднялись:

```bash
# ARI отвечает (используйте свой пароль)
curl -s -u zvonilka:замените-на-свой-пароль-из-ari.conf \
  http://127.0.0.1:8088/ari/asterisk/info | head -c 400

# Загружены PJSIP-endpoint'ы
docker compose exec asterisk asterisk -rx "pjsip show endpoints"

# Мост подключился к ARI — в логах ari-bridge должно быть:
# "ARI WebSocket подключён: http://127.0.0.1:8088/ari (app=zvonilka-ai)"
docker compose logs ari-bridge
```

Если меняли конфиги Asterisk вручную, перезагрузите их без перезапуска контейнера:

```bash
docker compose exec asterisk asterisk -rx "pjsip reload"
docker compose exec asterisk asterisk -rx "dialplan reload"
docker compose exec asterisk asterisk -rx "ari reload"
```

### 5. Запуск моста без Docker (опционально)

```bash
cd asterisk
ASTERISK_ARI_URL=http://127.0.0.1:8088/ari \
ASTERISK_ARI_USERNAME=zvonilka \
ASTERISK_ARI_PASSWORD=замените-на-свой-пароль-из-ari.conf \
ASTERISK_STASIS_APP=zvonilka-ai \
ELEVENLABS_API_KEY=sk_... \
BACKEND_BASE_URL=http://127.0.0.1:8000 \
EXTERNAL_MEDIA_HOST=127.0.0.1 \
EXTERNAL_MEDIA_PORT=12000 \
node ari_elevenlabs_bridge.js
```

Полный список переменных окружения и CLI-флагов: `node ari_elevenlabs_bridge.js --help`.

### 6. (Только для старых версий Docker Compose < 2.23)

Если `docker compose config` ругается на `configs: content`, создайте `asterisk/config/rtp.conf` вручную:

```ini
[general]
rtpstart=10000
rtpend=10100
rtpchecksums=no
strictrtp=yes
```

и добавьте в сервис `asterisk` в `docker-compose.yml`:

```yaml
    volumes:
      - ./config/rtp.conf:/etc/asterisk/rtp.conf:ro
```

(вместо блока `configs:`).

## Подключение своего телефона (сценарий 1)

Можно использовать смартфон с софтфоном **Linphone / Zoiper / MicroSIP** или SIP-телефон (IP-phone).

1. В `config/pjsip.conf` проверьте секцию `[100]`:
   - `context=from-my-phone`, `auth=100`, `aors=100`;
   - `allow=ulaw`, `allow=alaw`;
   - пароль в `[100] type=auth` замените на свой.
2. Перезагрузите PJSIP: `docker compose exec asterisk asterisk -rx "pjsip reload"`.
3. В софтфоне заведите SIP-аккаунт:
   - **Сервер / SIP-домен / Proxy**: IP или домен вашего сервера Asterisk (без `sip:`, без порта);
   - **Порт**: `5060`, транспорт **UDP**;
   - **Логин / Username**: `100`;
   - **Пароль**: из `[100] type=auth`;
   - **Локальный SIP-порт**: любой (например, 5060) — регистрация должна пройти успешно.
4. Проверьте регистрацию на сервере:

```bash
docker compose exec asterisk asterisk -rx "pjsip show contacts"
```

5. С телефона наберите **`777`** — Asterisk ответит, подключит `Stasis(zvonilka-ai)`, мост создаст бридж/ExternalMedia и откроет диалог с ElevenLabs. Завершите звонок кнопкой сброса — в логах моста и бэкенда появится событие `completed`.

## Исходящий звонок через Bluetooth с телефона с eSIM

На Linux проверена связка Galaxy S21 Ultra, BlueZ и Asterisk 22.12.0 с
`chan_mobile`. Номер для исходящих выбирает телефон. При двух SIM заранее
назначьте нужную линию для звонков. На время теста телефон работает с АТС
как с гарнитурой, поэтому после проверки отключите её.

В проверенном образе `andrius/asterisk:22` модуль отсутствовал. Для локального
стенда он собран отдельно из исходников той же версии с поддержкой BlueZ
и смонтирован вместе с `libbluetooth.so.3` в контейнер с сетью хоста.
Стандартный Compose для SIP этот модуль не устанавливает.

1. Выполните сопряжение в Bluetooth. В `chan_mobile.conf` укажите адаптер,
   затем в консоли Asterisk выполните `mobile search` при открытых настройках
   Bluetooth телефона. Возьмите порт из строки типа `Phone`.
2. Заполните локальную конфигурацию и перезапустите Asterisk.

   ```ini
   [general]
   interval=10
   [adapter]
   id=laptop
   address=<адрес Bluetooth ноутбука>
   [galaxy]
   address=<адрес Bluetooth телефона>
   port=<порт из mobile search>
   adapter=laptop
   sms=no
   context=mobile-incoming
   ```

3. Проверьте `mobile show devices`. Для `galaxy` ожидается `Yes Free`.
   В `ari show apps` должен присутствовать `zvonilka-ai`. Оставьте ARI
   на `127.0.0.1` и используйте отдельный пароль. Для одиночной проверки
   запускайте приложение с `create_app(start_dialer=False)` и изолированным
   каталогом данных, без автоматического запуска кампаний.
4. Для маршрута Asterisk используйте `ASTERISK_ENDPOINT_TEMPLATE=Mobile/galaxy/{to}`
   с номером в формате `+7…`. Проверенный запрос ARI содержал `formats=slin`.
   В журнале моста после разговора проверьте счётчики `RTP` и реплики обеих сторон.

### Качество звука на мобильной линии

Для тестового агента в ElevenLabs задано усиление речи `tts.gain_db=9` и фон
`office1` с громкостью `0.06`. Усиление применяется до смешивания с фоном.
При синхронизации кампании громкость фона берётся из настроек сервера.
Мост не усиливает весь поток повторно.

Если при старте моста заданы `ELEVENLABS_AGENT_ID` и ключ, мост заранее
запрашивает одноразовый адрес для этого агента и хранит его до минуты.
Соединение с голосовым агентом открывается после ответа.
Для PCM 16 кГц мост фильтрует частоты перед понижением частоты дискретизации,
сохраняет состояние фильтра между фрагментами и смягчает пики.
Перед началом воспроизведения коротких фрагментов мост может накопить
до 40 мс звука. Пакеты RTP всегда содержат 160 отсчётов. Счётчик
`queueEmpty` включает естественные паузы и сам по себе не измеряет потери пакетов.

## Подключение своей SIM-карты через GSM-SIP шлюз (сценарий 2)

Подойдёт **GoIP (1/4/8/32 порта)**, Yeastar TG, аналоговый GSM-шлюз или Android-приложение «SIP-GSM шлюз». Шлюз принимает SIP-вызов от Asterisk и сам набирает номер через вашу SIM-карту (либо принимает входящие GSM-звонки и передаёт их в Asterisk).

### Вариант A — Asterisk регистрируется на GSM-шлюзе (по умолчанию в примере)

1. В веб-интерфейсе шлюза создайте SIP-аккаунт (например, `gsm` / пароль) и разрешите входящие SIP-вызовы на GSM-линию.
2. В `config/pjsip.conf` в секции `[gsm-gateway]`:
   - `[gsm-gateway] type=auth`: `username=gsm`, `password=...`;
   - `[gsm-gateway] type=aor`: `contact=sip:<IP_ШЛЮЗА>:5060`;
   - `[gsm-gateway-reg]`: `server_uri`/`client_uri` с тем же IP и логином.
3. Перезагрузите PJSIP.
4. Проверка исходящего: с софтфона `100` наберите `9` + 10 цифр номера (например, `9991234567`) — dialplan отбросит `9` и вызовет `PJSIP/9991234567@gsm-gateway`. Набор с префиксом `9XXXXXXXXXX` описан в `[from-my-phone]`/`[zvonilka-outbound]`.
5. Проверка входящего: позвоните на SIM-карту с другого телефона — шлюз отправит вызов в контекст `from-gsm-gateway`, и зазвонит ваш софтфон `100`.
6. Для автозвона из Zvonilka через GSM-шлюз укажите в настройках Asterisk `ASTERISK_SIP_TRUNK=gsm-gateway`. Если шлюз принимает номер без `+7` (только 10 цифр), задайте шаблон канала `ASTERISK_ENDPOINT_TEMPLATE=PJSIP/{digits}@gsm-gateway` (поддерживаются `{to}`, `{digits}`, `{trunk}`, `{context}`, `{caller_id}`).

### Вариант B — GSM-шлюз сам регистрируется на Asterisk

1. В веб-интерфейсе шлюза пропишите SIP-сервер = IP Asterisk, логин/пароль `gsm`/ваш пароль.
2. В `config/pjsip.conf` закомментируйте `[gsm-gateway-reg]`, уберите статический `contact=` из `[gsm-gateway] type=aor`, а в `[gsm-gateway] type=endpoint` добавьте `auth=gsm-gateway-in` и раскомментируйте секцию `[gsm-gateway-in] type=auth`.
3. Перезагрузите PJSIP и проверьте, что контакт появился в `pjsip show contacts`.

## Подключение внешнего российского SIP-транка (сценарий 3)

Подходит Zadarma, Манго Телеком, Ростелеком, МТС Exolve, МегаФон ВАТС и др.

1. В личном кабинете провайдера возьмите:
   - адрес SIP-сервера (например, `sip.zadarma.com`, `sip.mango-office.ru`, `sip.rt.ru` — уточняйте в кабинете);
   - SIP-логин и пароль;
   - исходящий номер CallerID (в формате, который требует провайдер: `+7...` или 10 цифр).
2. В `config/pjsip.conf` замените в `[sip-trunk]`, `[sip-trunk-auth]`, `[sip-trunk] type=aor`, `[sip-trunk-reg]`, `[sip-trunk-identify]`:
   - `sip.zadarma.com` → реальный адрес SIP-сервера вашего провайдера (для Манго/Ростелекома — из их кабинета);
   - `sip-login` / `change-me-sip-trunk-password` → ваши логин и пароль;
   - `from_user` / `contact_user` / `callerid` → ваш номер;
   - `match=` в `[sip-trunk-identify]` → IP/домен провайдера для входящих.
   Если провайдер не требует регистрации (транк по IP), закомментируйте секцию `[sip-trunk-reg]`.
3. Перезагрузите PJSIP и проверьте:
   ```bash
   docker compose exec asterisk asterisk -rx "pjsip show registrations"
   docker compose exec asterisk asterisk -rx "pjsip show endpoint sip-trunk"
   ```
4. Проверочный исходящий звонок с софтфона: наберите `+7XXXXXXXXXX` или `8XXXXXXXXXX` — вызов уйдёт через `PJSIP/${EXTEN}@sip-trunk`.
5. Для автозвона из Zvonilka укажите `ASTERISK_SIP_TRUNK=sip-trunk` и `ASTERISK_CALLER_ID=+7...`.

### Вариант 4: прямой SIP-транк ElevenLabs (опционально)

Если вы не хотите использовать ARI-мост и предпочитаете нативный SIP-транк ElevenLabs Agents, замените в блоке `[elevenlabs-sip]` файла `config/pjsip.conf` логин/пароль на выданные в ElevenLabs Agents → Phone Numbers → SIP trunking (адрес `sip.rtc.elevenlabs.io:5060`, входящие попадают в контекст `from-elevenlabs`). Для основного сценария Zvonilka с собственной АТС этот endpoint не используется и может быть закомментирован.

## Настройка Zvonilka и тестовый звонок

### 1. Поднимите бэкенд и веб-интерфейс Zvonilka

Запустите бэкенд (порт `8000`) и веб-интерфейс (порт `5173`), как описано в корневом `README.md` (например, `./dev.sh`). Убедитесь, что в настройках Zvonilka задан `ELEVENLABS_API_KEY` и создан/выбран агент ElevenLabs.

### 2. Укажите Asterisk в интерфейсе Zvonilka

Откройте веб-интерфейс Zvonilka:

**«Настройки сервера» → вкладка «Телефония» → «Своя АТС Asterisk»** (или заполните те же параметры в `backend/.env` / через `POST /api/settings/credentials`):

| Поле / переменная | Значение |
| :--- | :--- |
| Провайдер телефонии (`TELEPHONY_PROVIDER`) | `asterisk` |
| URL ARI (`ASTERISK_ARI_URL`) | `http://127.0.0.1:8088/ari` |
| Пользователь ARI (`ASTERISK_ARI_USERNAME`) | `zvonilka` |
| Пароль ARI (`ASTERISK_ARI_PASSWORD`) | пароль из `config/ari.conf` |
| Stasis-приложение (`ASTERISK_STASIS_APP`) | `zvonilka-ai` |
| SIP-транк / GSM-шлюз (`ASTERISK_SIP_TRUNK`) | `sip-trunk` или `gsm-gateway` (можно пусто для Local-маршрута через `zvonilka-outbound`) |
| CallerID (`ASTERISK_CALLER_ID`) | ваш номер `+7...` или внутренний `100` |
| Контекст (`ASTERISK_CONTEXT`) | `zvonilka-outbound` |
| Шаблон endpoint (`ASTERISK_ENDPOINT_TEMPLATE`) | опционально, например `PJSIP/{digits}@gsm-gateway` |
| Публичный URL вебхуков (`PUBLIC_WEBHOOK_BASE_URL`) | `http://127.0.0.1:8000` (или публичный URL, доступный с Asterisk/моста) |

Нажмите **«Проверить соединение АТС»** — бэкенд обратится к `GET /ari/asterisk/info` и покажет версию Asterisk. Кнопка **«Загрузить номера АТС»** (или `GET /api/telephony/asterisk/endpoints`) покажет список PJSIP-endpoint'ов (`100`, `gsm-gateway`, `sip-trunk`).

Если удобнее настроить через `backend/.env`:

```env
TELEPHONY_PROVIDER=asterisk
ASTERISK_ARI_URL=http://127.0.0.1:8088/ari
ASTERISK_ARI_USERNAME=zvonilka
ASTERISK_ARI_PASSWORD=замените-на-свой-пароль-из-ari.conf
ASTERISK_STASIS_APP=zvonilka-ai
ASTERISK_SIP_TRUNK=sip-trunk
ASTERISK_CALLER_ID=+79990000000
ASTERISK_CONTEXT=zvonilka-outbound
ASTERISK_ENDPOINT_TEMPLATE=
PUBLIC_WEBHOOK_BASE_URL=http://127.0.0.1:8000
```

### 3. Тестовый звонок с вашего телефона (номер 777)

1. Убедитесь, что софтфон `100` зарегистрирован (`pjsip show contacts`), а в `asterisk/.env` задан `ELEVENLABS_API_KEY`, а в `config/extensions.conf` (или `ELEVENLABS_AGENT_ID` в `.env`) — `agent_id` агента ElevenLabs.
2. Наберите с телефона **`777`**.
3. Asterisk ответит и выполнит `Stasis(zvonilka-ai)`; мост:
   - прочитает переменные `ZVONILKA_*` (`attempt_id=test-...`, `agent_id`, URL вебхука и прокси инструментов);
   - создаст микширующий bridge, добавит канал и ExternalMedia (RTP `ulaw` на UDP `12000`);
   - отправит в бэкенд вебхук `answered`;
   - подключится к ElevenLabs с `dynamic_variables` (`supplier_name`, `supplier_greeting_tts`, `caller_phone` и т.д.) — агент поздоровается и начнёт диалог.
4. Говорите в телефон: проверьте barge-in (перебейте агента — фраза должна сразу прерваться), спросите по базе знаний (сработает `client_tool_call` → `/api/tools/execute` → `client_tool_result`).
5. Положите трубку — мост получит `ChannelDestroyed`, отправит финальный вебхук с транскриптом, `elevenlabs_conversation_id`, кодом причины (`cause`/`cause_txt`) и освободит bridge/сокет/WebSocket.

Отладка в реальном времени:

```bash
docker compose logs -f asterisk ari-bridge
# и логи бэкенда Zvonilka — там видны входящие вебхуки и вызовы инструментов
```

### 4. Тестовый исходящий звонок из Zvonilka

1. В кампании выберите контакт (или используйте форму тестового звонка) и укажите телефон, который хотите набрать, — например, ваш софтфон `100` (если в кампании/настройках разрешён внутренний номер) или реальный номер через SIP-транк/GSM-шлюз.
2. Убедитесь, что провайдер кампании/сервера — `asterisk`. Бэкенд вызовет `POST /api/telephony/asterisk/dial` → ARI `POST /channels`:
   - channelId `ast-<attempt_id>`, endpoint `PJSIP/{to}@{ASTERISK_SIP_TRUNK}` (или `Local/{to}@zvonilka-outbound`), Stasis-приложение `zvonilka-ai`;
   - переменные `ZVONILKA_ATTEMPT_ID`, `ZVONILKA_CAMPAIGN_ID`, `ZVONILKA_TO`, `ZVONILKA_ELEVENLABS_AGENT_ID`, `ZVONILKA_WEBHOOK_URL`, `ZVONILKA_TOOL_PROXY_URL` и др.
3. После ответа абонента мост подключает ElevenLabs и отправляет `answered`; далее идут `ringing`/`answered` и финальное событие (`completed`, `busy`, `no_answer`, `rejected`, `failed` или `silence_timeout`) на `POST /api/webhooks/asterisk/call-event`.
4. При необходимости прервите звонок из интерфейса — бэкенд вызовет `DELETE /ari/channels/{channelId}` (`POST /api/telephony/asterisk/hangup`), мост корректно завершит сессию.

## Как работает мост

- **Подключение к ARI:** WebSocket `ws(s)://<ASTERISK_ARI_URL>/events?app=zvonilka-ai&subscribeAll=false` с Basic Auth и `api_key` в query; при обрыве — автоматическое переподключение с экспоненциальной задержкой (`1 → 2 → 4 → ... → 30 с`).
- **StasisStart:** чтение переменных `ZVONILKA_*` через `GET /ari/channels/{id}/variable` (с резервом из `args` Stasis), `POST /ari/bridges?type=mixing`, добавление канала, `POST /ari/channels/externalMedia` (`format=ulaw`, `encapsulation=rtp`, `transport=udp`, `connection_type=client`, `direction=both`), добавление ExternalMedia в bridge. UDP-сокет привязывается к `0.0.0.0:<EXTERNAL_MEDIA_PORT + N>` (по сокету на звонок).
- **Ответ и медиа:** при `ChannelStateChange` `Up` (или `StasisStart` уже в состоянии `Up`) отправляется идемпотентный вебхук `answered`, открывается WebSocket ElevenLabs. Сначала запрашивается signed URL (`GET /v1/convai/conversation/get-signed-url` с `xi-api-key`), при неудаче — прямое подключение к `wss://api.elevenlabs.io/v1/convai/conversation?agent_id=...`. Аудио: RTP `ulaw` 8 кГц → PCM16 (ресемплинг 8→16 кГц, либо формат из `conversation_initiation_metadata`) → `user_audio_chunk`; ответы агента (`audio`) → PCM16 → `ulaw` 8 кГц → очередь RTP (пакеты по 20 мс/160 сэмплов, при отсутствии речи отправляется ulaw-тишина `0xFF`).
- **Barge-in:** событие `interruption` немедленно очищает очередь исходящего RTP (`outboundChunks`) и отбрасывает устаревшие аудио-события с `event_id` меньше кода прерывания — агент замолкает без задержки.
- **Инструменты:** `client_tool_call` → `POST {ZVONILKA_TOOL_PROXY_URL}` (`/api/tools/execute`) с `attempt_id`, `campaign_id`, `tool_name`, `parameters` (таймаут 4 с) → `client_tool_result` с `tool_call_id`, `result`, `is_error`. При таймауте/ошибке агенту возвращается текст `TIMEOUT: Внешний сервис не ответил за 3 секунды.`.
- **Транскрипт:** события `user_transcript` / `agent_response` (и корректировка `agent_response_correction`) пишутся в `transcript` с ролями `user`/`agent` и `timestamp_sec` от момента ответа.
- **Тишина:** таймер `ZVONILKA_SILENCE_HANGUP_SECONDS` (по умолчанию 8 с, `0` — выключен) сбрасывается на репликах, аудио агента, barge-in и вызовах инструментов. При истечении отправляется вебхук `silence_timeout`, канал кладётся, ресурсы освобождаются.
- **Завершение:** `ChannelDestroyed` маппит ISDN cause: `17 → busy`, `18/19 → no_answer`, `21 → rejected`, `16 → completed` (если был ответ) или `no_answer` (если не ответили), остальные → `failed`. Отправляется финальный идемпотентный вебхук (`event_id = evt_<attempt_id>_<event_type>`) с `transcript`, `elevenlabs_conversation_id`, `cause`, `cause_txt`, `channel_id`, `metadata`; затем удаляются ExternalMedia-канал, bridge, закрываются сокет и WebSocket. При штатном закрытии WebSocket агентом (`code 1000`, например встроенный `end_call`) звонок завершается как `completed` с `metadata.ended_by = "agent_end_call"`.

### Переменные окружения моста

| Переменная | По умолчанию | Описание |
| :--- | :--- | :--- |
| `ASTERISK_ARI_URL` | `http://127.0.0.1:8088/ari` | Базовый URL ARI (REST и WebSocket) |
| `ASTERISK_ARI_USERNAME` | `zvonilka` | Пользователь ARI |
| `ASTERISK_ARI_PASSWORD` | — | Пароль ARI (обязательно совпадает с `ari.conf`) |
| `ASTERISK_STASIS_APP` | `zvonilka-ai` | Имя Stasis-приложения |
| `ELEVENLABS_API_KEY` | — | API-ключ ElevenLabs (`xi-api-key`) |
| `ELEVENLABS_AGENT_ID` | — | Опциональный `agent_id` по умолчанию (если не передан в `ZVONILKA_ELEVENLABS_AGENT_ID`) |
| `BACKEND_BASE_URL` | `http://127.0.0.1:8000` | Базовый URL бэкенда Zvonilka (резерв для URL вебхука/инструментов) |
| `EXTERNAL_MEDIA_HOST` | `127.0.0.1` | Адрес, куда Asterisk отправляет RTP ExternalMedia (`external_host` в ARI) |
| `EXTERNAL_MEDIA_PORT` | `12000` | Начальный UDP-порт; при параллельных звонках занимаются `12000, 12001, ...` |
| `EXTERNAL_MEDIA_BIND_HOST` | `0.0.0.0` | Локальный адрес привязки UDP-сокета (удобно для контейнерных сетей) |

### Переменные канала, которые читает мост

`ZVONILKA_ATTEMPT_ID`, `ZVONILKA_CAMPAIGN_ID`, `ZVONILKA_TO`, `ZVONILKA_CALLER_ID`, `ZVONILKA_SUPPLIER_NAME`, `ZVONILKA_SUPPLIER_NAME_TTS`, `ZVONILKA_SUPPLIER_GREETING_TTS`, `ZVONILKA_LEAD_SOURCE`, `ZVONILKA_CALLBACK_CROP`, `ZVONILKA_CALLBACK_CROP_SPOKEN`, `ZVONILKA_PREVIOUS_TOUCHES_SUMMARY`, `ZVONILKA_ELEVENLABS_AGENT_ID`, `ZVONILKA_SILENCE_HANGUP_SECONDS`, `ZVONILKA_WEBHOOK_URL`, `ZVONILKA_TOOL_PROXY_URL`.

## Диагностика

| Симптом | Что проверить |
| :--- | :--- |
| `ari-bridge` пишет `ARI WebSocket закрыт` и переподключается | Пароль/логин в `asterisk/.env` и `config/ari.conf`, `enabled=yes` в `ari.conf`, `enabled=yes` и `bindport=8088` в `http.conf`; `curl -u ... http://127.0.0.1:8088/ari/asterisk/info` |
| В логах `Сессия ...: сбой (missing_parameters)` | Не передан `ZVONILKA_ELEVENLABS_AGENT_ID` (заполните `ZVONILKA_TEST_AGENT_ID` в `extensions.conf` или `ELEVENLABS_AGENT_ID` в `.env`) |
| В логах `Сессия ...: сбой (elevenlabs_connect_error/... )` | Проверьте `ELEVENLABS_API_KEY`, `agent_id`, доступность `api.elevenlabs.io` по HTTPS/WSS |
| Слышно только в одну сторону / нет звука | Откройте `10000-10100/udp` и `12000-12199/udp` в файрволе; при NAT/VPS раскомментируйте `external_media_address`/`external_signaling_address` в `pjsip.conf`; проверьте логи `pjsip set logger on` |
| Телефон `100` не регистрируется | `docker compose exec asterisk asterisk -rx "pjsip show endpoints"`, пароль/логин/порт 5060 UDP, совпадение `auth=100`/`aors=100`, открыт ли `5060/udp` |
| Исходящий через GSM-шлюз не идёт | Проверьте `pjsip show registrations`/`pjsip show endpoint gsm-gateway`, IP шлюза в `contact`, логин/пароль в `[gsm-gateway-auth]`; для автозвона из Zvonilka при необходимости задайте `ASTERISK_ENDPOINT_TEMPLATE=PJSIP/{digits}@gsm-gateway` |
| Вебхуки не доходят до Zvonilka | `BACKEND_BASE_URL` в `asterisk/.env` должен быть доступен из контейнера моста; при `network_mode: host` это `http://127.0.0.1:8000`; `PUBLIC_WEBHOOK_BASE_URL` в бэкенде передаётся в `ZVONILKA_WEBHOOK_URL` |
| Звонок зависает при молчании | Проверьте `ZVONILKA_SILENCE_HANGUP_SECONDS` (в секундах; `0` отключает таймер) |

## Особенности и ограничения

- **Запись разговора:** мост не записывает аудио в файл, поле `recording_url` в вебхуках передаётся как `null`. При необходимости включите запись в dialplan (например, `MixMonitor`) или на стороне Asterisk.
- **G.711 µ-law на плече Asterisk.** ExternalMedia создаётся с `format=ulaw` (8 кГц, моно). Форматы ElevenLabs берутся из `conversation_initiation_metadata`. Для исходящего PCM 16 кГц используется фильтр низких частот, для `ulaw_8000` преобразование не требуется.
- **Параллельные звонки:** каждый звонок занимает отдельный UDP-порт из диапазона `EXTERNAL_MEDIA_PORT..+199` и отдельный bridge; при 200 одновременных звонках увеличьте `EXTERNAL_MEDIA_PORT`/диапазон.
- **Безопасность:** замените все пароли из примеров (`ari.conf`, `pjsip.conf`), не публикуйте порт `8088` в интернет без TLS/ограничений, используйте отдельный SIP-пароль для телефона и транка.
- **Таймаут тишины и финальный вебхук:** при срабатывании `silence_timeout` или ошибке WebSocket мост отправляет терминальное событие и завершает звонок, чтобы не продублировать его вторым терминальным событием из `ChannelDestroyed` (бэкенд также дедуплицирует события по `event_id`).
