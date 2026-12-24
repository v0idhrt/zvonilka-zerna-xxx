#!/usr/bin/env node
/**
 * Zvonilka — мост Asterisk ARI (ExternalMedia RTP) <-> ElevenLabs Conversational AI.
 *
 * Нулевые зависимости: только встроенные модули Node.js 22+ (WebSocket, fetch, dgram, crypto).
 *
 * Что делает мост:
 *  - подключается к Asterisk ARI WebSocket (/ari/events) и слушает Stasis-приложение;
 *  - на StasisStart читает переменные канала ZVONILKA_* и собирает микширующий бридж:
 *    канал звонка + ExternalMedia (ulaw/rtp/udp) + локальный UDP-сокет;
 *  - после ответа абонента поднимает WebSocket ElevenLabs ConvAI, передаёт dynamic_variables,
 *    конвертирует G.711 ulaw 8 кГц <-> PCM16 (8/16 кГц и другие форматы из метаданных);
 *  - поддерживает barge-in (событие interruption немедленно очищает очередь исходящего RTP);
 *  - проксирует client_tool_call в бэкенд Zvonilka (/api/tools/execute) и возвращает client_tool_result;
 *  - ведёт транскрипт, сторожит тишину и отправляет идемпотентные вебхуки
 *    /api/webhooks/asterisk/call-event (event_id = evt_<attempt_id>_<event_type>).
 */

"use strict";

const dgram = require("node:dgram");
const { randomUUID } = require("node:crypto");

const ELEVENLABS_WS_URL = "wss://api.elevenlabs.io/v1/convai/conversation";
const ELEVENLABS_SIGNED_URL_API =
  "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url";
const MEDIA_CHANNEL_PREFIX = "zvonilka-media-";
const DEFAULT_CAMPAIGN_ID = "agro-procurement-default";
const IS_MAIN = require.main === module;

const CHANNEL_VARIABLES = [
  "ZVONILKA_ATTEMPT_ID",
  "ZVONILKA_CAMPAIGN_ID",
  "ZVONILKA_TO",
  "ZVONILKA_CALLER_ID",
  "ZVONILKA_SUPPLIER_NAME",
  "ZVONILKA_SUPPLIER_NAME_TTS",
  "ZVONILKA_SUPPLIER_GREETING_TTS",
  "ZVONILKA_LEAD_SOURCE",
  "ZVONILKA_CALLBACK_CROP",
  "ZVONILKA_CALLBACK_CROP_SPOKEN",
  "ZVONILKA_PREVIOUS_TOUCHES_SUMMARY",
  "ZVONILKA_ELEVENLABS_AGENT_ID",
  "ZVONILKA_SILENCE_HANGUP_SECONDS",
  "ZVONILKA_WEBHOOK_URL",
  "ZVONILKA_TOOL_PROXY_URL",
];

const ISDN_CAUSE_TEXT = {
  1: "Unallocated number",
  16: "Normal Clearing",
  17: "User busy",
  18: "No user responding",
  19: "No answer from user (user alerted)",
  21: "Call rejected",
  22: "Number changed",
  27: "Destination out of order",
  28: "Invalid number format",
  29: "Facility rejected",
  31: "Normal, unspecified",
  34: "No circuit/channel available",
  38: "Network out of order",
  41: "Temporary failure",
  42: "Switching equipment congestion",
  47: "Resources unavailable",
  50: "Requested facility not subscribed",
  57: "Bearer capability not authorized",
  58: "Bearer capability not presently available",
  65: "Bearer capability not implemented",
  69: "Requested facility not implemented",
  79: "Service or option not available",
  88: "Incompatible destination",
  95: "Invalid message",
  96: "Mandatory information element missing",
  97: "Message type non-existent",
  99: "Information element non-existent",
  100: "Invalid information element contents",
  101: "Message not compatible with call state",
  102: "Recovery on timer expiry",
  111: "Protocol error",
  127: "Interworking, unspecified",
};

const ULAW_SILENCE_BYTE = 0xff;
const RTP_PACKET_SAMPLES = 160; // 20 мс при 8 кГц
const RTP_PUMP_INTERVAL_MS = 20;
const MAX_PENDING_INBOUND_BYTES = 32000; // ~4 с ulaw 8 кГц до прихода метаданных
const MAX_OUTBOUND_QUEUE_BYTES = 240000; // ~30 с ulaw 8 кГц
const WS_CONNECT_TIMEOUT_MS = 15000;
const WEBHOOK_TIMEOUT_MS = 5000;
const TOOL_PROXY_TIMEOUT_MS = 4000;

const defaultLogFn = (level, message) => {
  const line = `[${new Date().toISOString()}] [${level}] ${message}`;
  if (level === "ERROR") console.error(line);
  else if (level === "WARN") console.warn(line);
  else console.log(line);
};

let logFn = defaultLogFn;

function logInfo(message) {
  logFn("INFO", message);
}
function logWarn(message) {
  logFn("WARN", message);
}
function logError(message) {
  logFn("ERROR", message);
}

// ---------------------------------------------------------------------------
// Конфигурация (переменные окружения + опциональные CLI-флаги)
// ---------------------------------------------------------------------------

const CLI_ENV_FLAGS = {
  "--ari-url": "ASTERISK_ARI_URL",
  "--ari-username": "ASTERISK_ARI_USERNAME",
  "--ari-password": "ASTERISK_ARI_PASSWORD",
  "--stasis-app": "ASTERISK_STASIS_APP",
  "--elevenlabs-api-key": "ELEVENLABS_API_KEY",
  "--elevenlabs-agent-id": "ELEVENLABS_AGENT_ID",
  "--backend-base-url": "BACKEND_BASE_URL",
  "--external-media-host": "EXTERNAL_MEDIA_HOST",
  "--external-media-port": "EXTERNAL_MEDIA_PORT",
  "--external-media-bind-host": "EXTERNAL_MEDIA_BIND_HOST",
};

function printHelp() {
  console.log(`Мост Asterisk ARI <-> ElevenLabs ConvAI (Zvonilka)

Использование:
  node ari_elevenlabs_bridge.js [--флаг значение]

Переменные окружения (основной способ настройки):
  ASTERISK_ARI_URL              URL ARI (по умолчанию http://127.0.0.1:8088/ari)
  ASTERISK_ARI_USERNAME         Пользователь ARI (из ari.conf)
  ASTERISK_ARI_PASSWORD         Пароль ARI (из ari.conf)
  ASTERISK_STASIS_APP           Имя Stasis-приложения (по умолчанию zvonilka-ai)
  ELEVENLABS_API_KEY            API-ключ ElevenLabs (xi-api-key)
  ELEVENLABS_AGENT_ID           Опциональный agent_id по умолчанию, если не передан в ZVONILKA_ELEVENLABS_AGENT_ID
  BACKEND_BASE_URL              Базовый URL бэкенда Zvonilka (по умолчанию http://127.0.0.1:8000)
  EXTERNAL_MEDIA_HOST           Адрес, куда Asterisk шлёт RTP ExternalMedia (по умолчанию 127.0.0.1)
  EXTERNAL_MEDIA_PORT           Начальный UDP-порт Media-сокета (по умолчанию 12000; далее 12001, 12002...)
  EXTERNAL_MEDIA_BIND_HOST      Адрес привязки UDP-сокета (по умолчанию 0.0.0.0)

CLI-флаги (переопределяют переменные окружения):
  --ari-url, --ari-username, --ari-password, --stasis-app,
  --elevenlabs-api-key, --elevenlabs-agent-id, --backend-base-url,
  --external-media-host, --external-media-port, --external-media-bind-host
  -h, --help                    Показать эту справку
`);
}

function applyCliArgs(argv) {
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--help" || arg === "-h") {
      printHelp();
      process.exit(0);
    }
    let flag = arg;
    let value;
    const eqIndex = arg.indexOf("=");
    if (arg.startsWith("--") && eqIndex > 0) {
      flag = arg.slice(0, eqIndex);
      value = arg.slice(eqIndex + 1);
    }
    const envName = CLI_ENV_FLAGS[flag];
    if (!envName) {
      if (arg.startsWith("-")) {
        logWarn(`Неизвестный аргумент: ${arg}`);
      }
      continue;
    }
    if (value === undefined) {
      i += 1;
      value = argv[i];
    }
    if (value === undefined) {
      logWarn(`Для флага ${flag} не указано значение`);
      continue;
    }
    process.env[envName] = value;
  }
}

function parsePositiveInt(raw, fallback) {
  const parsed = Number.parseInt(String(raw ?? ""), 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function loadConfig(env = process.env) {
  return {
    ariUrl: String(env.ASTERISK_ARI_URL || "http://127.0.0.1:8088/ari")
      .trim()
      .replace(/\/+$/, ""),
    ariUsername: String(env.ASTERISK_ARI_USERNAME || "zvonilka"),
    ariPassword: String(env.ASTERISK_ARI_PASSWORD || ""),
    stasisApp: String(env.ASTERISK_STASIS_APP || "zvonilka-ai").trim() || "zvonilka-ai",
    elevenLabsApiKey: String(env.ELEVENLABS_API_KEY || "").trim(),
    defaultAgentId: String(env.ELEVENLABS_AGENT_ID || "").trim(),
    backendBaseUrl: String(env.BACKEND_BASE_URL || "http://127.0.0.1:8000")
      .trim()
      .replace(/\/+$/, ""),
    externalMediaHost: String(env.EXTERNAL_MEDIA_HOST || "127.0.0.1").trim() || "127.0.0.1",
    externalMediaPort: parsePositiveInt(env.EXTERNAL_MEDIA_PORT, 12000),
    externalMediaBindHost: String(env.EXTERNAL_MEDIA_BIND_HOST || "0.0.0.0").trim() || "0.0.0.0",
  };
}

if (IS_MAIN) {
  applyCliArgs(process.argv.slice(2));
}

const config = loadConfig();

// ---------------------------------------------------------------------------
// G.711 µ-law <-> PCM16 и ресемплинг
// ---------------------------------------------------------------------------

const ULAW_DECODE_TABLE = (() => {
  const table = new Int16Array(256);
  for (let i = 0; i < 256; i += 1) {
    const inverted = ~i & 0xff;
    let sample = ((inverted & 0x0f) << 3) + 0x84;
    sample <<= (inverted & 0x70) >> 4;
    table[i] = (inverted & 0x80) !== 0 ? 0x84 - sample : sample - 0x84;
  }
  return table;
})();

function ulawToPcm16(ulawBytes) {
  const out = new Int16Array(ulawBytes.length);
  for (let i = 0; i < ulawBytes.length; i += 1) {
    out[i] = ULAW_DECODE_TABLE[ulawBytes[i] & 0xff];
  }
  return out;
}

function pcm16ToUlaw(samples) {
  const out = Buffer.allocUnsafe(samples.length);
  for (let i = 0; i < samples.length; i += 1) {
    let pcm = samples[i];
    let sign = 0;
    if (pcm < 0) {
      pcm = -pcm;
      sign = 0x80;
    }
    if (pcm > 32635) {
      pcm = 32635;
    }
    pcm += 0x84;
    let exponent = 7;
    for (let mask = 0x4000; (pcm & mask) === 0 && exponent > 0; mask >>= 1) {
      exponent -= 1;
    }
    const mantissa = (pcm >> (exponent + 3)) & 0x0f;
    out[i] = ~(sign | (exponent << 4) | mantissa) & 0xff;
  }
  return out;
}

function pcm16ToBuffer(samples) {
  const buf = Buffer.allocUnsafe(samples.length * 2);
  for (let i = 0; i < samples.length; i += 1) {
    buf.writeInt16LE(samples[i], i * 2);
  }
  return buf;
}

function bufferToPcm16(buf) {
  const sampleCount = Math.floor(buf.length / 2);
  const out = new Int16Array(sampleCount);
  for (let i = 0; i < sampleCount; i += 1) {
    out[i] = buf.readInt16LE(i * 2);
  }
  return out;
}

function resampleLinear(samples, fromRate, toRate) {
  if (fromRate === toRate || samples.length === 0) {
    return samples;
  }
  if (fromRate === 8000 && toRate === 16000) {
    const upsampled = new Int16Array(samples.length * 2);
    for (let i = 0; i < samples.length; i += 1) {
      const value = samples[i];
      upsampled[i * 2] = value;
      upsampled[i * 2 + 1] = value;
    }
    return upsampled;
  }
  const outLength = Math.max(1, Math.round((samples.length * toRate) / fromRate));
  const ratio = fromRate / toRate;
  const out = new Int16Array(outLength);
  for (let i = 0; i < outLength; i += 1) {
    const srcPos = i * ratio;
    const i0 = Math.min(Math.floor(srcPos), samples.length - 1);
    const i1 = Math.min(i0 + 1, samples.length - 1);
    const frac = srcPos - i0;
    const value = Math.round(samples[i0] * (1 - frac) + samples[i1] * frac);
    out[i] = Math.max(-32768, Math.min(32767, value));
  }
  return out;
}

function parseAudioFormat(format) {
  const value = String(format || "pcm_16000").trim().toLowerCase();
  if (value === "ulaw_8000") {
    return { codec: "ulaw", rate: 8000 };
  }
  const match = /^pcm_(\d+)$/.exec(value);
  if (match) {
    const rate = Number.parseInt(match[1], 10);
    if (Number.isFinite(rate) && rate > 0) {
      return { codec: "pcm", rate };
    }
  }
  return { codec: "pcm", rate: 16000 };
}

// Low-pass before 16 → 8 kHz decimation. Preserve phase and history across WS chunks.
const TELEPHONE_FIR = (() => {
  const taps = Array.from({ length: 63 }, (_, i) => {
    const n = i - 31;
    const sinc = n ? Math.sin(0.45 * Math.PI * n) / (Math.PI * n) : 0.45;
    return sinc * (0.54 + 0.46 * Math.cos(Math.PI * n / 31));
  });
  const sum = taps.reduce((a, b) => a + b);
  return taps.map(x => x / sum);
})();

function decimateSpeech(samples, state) {
  const taps = TELEPHONE_FIR;
  const history = state.history ??= new Int16Array(taps.length);
  let pos = state.pos ?? 0;
  let phase = state.phase ?? 0;
  const out = new Int16Array(Math.floor((samples.length + phase) / 2));
  let written = 0;
  for (const sample of samples) {
    history[pos] = sample;
    pos = (pos + 1) % history.length;
    phase ^= 1;
    if (phase) continue;
    let value = 0;
    for (let j = 0, k = pos; j < taps.length; j++) {
      value += history[k] * taps[j];
      if (++k === history.length) k = 0;
    }
    // Soft knee for isolated peaks. Agent gain is applied before the office mix.
    const peak = Math.abs(value);
    if (peak > 26000) value = Math.sign(value) * (26000 + 5200 * Math.tanh((peak - 26000) / 5200));
    out[written++] = Math.round(value);
  }
  state.pos = pos;
  state.phase = phase;
  return out;
}

function encodeUserAudioForElevenLabs(ulawBytes, format) {
  const parsed = parseAudioFormat(format);
  if (parsed.codec === "ulaw") {
    return ulawBytes.toString("base64");
  }
  const pcm8k = ulawToPcm16(ulawBytes);
  const resampled = resampleLinear(pcm8k, 8000, parsed.rate);
  return pcm16ToBuffer(resampled).toString("base64");
}

function decodeAgentAudioForRtp(base64Audio, format, state = {}) {
  let raw = Buffer.from(String(base64Audio || ""), "base64");
  if (raw.length === 0) {
    return Buffer.alloc(0);
  }
  const parsed = parseAudioFormat(format);
  if (parsed.codec === "ulaw") {
    return raw;
  }
  if (parsed.rate === 16000) {
    if (state.trailing) raw = Buffer.concat([state.trailing, raw]);
    state.trailing = raw.length % 2 ? raw.subarray(-1) : null;
    return pcm16ToUlaw(decimateSpeech(bufferToPcm16(raw), state));
  }
  const pcm = bufferToPcm16(raw);
  const pcm8k = resampleLinear(pcm, parsed.rate, 8000);
  return pcm16ToUlaw(pcm8k);
}

// ---------------------------------------------------------------------------
// RTP (G.711 µ-law 8 кГц, ExternalMedia)
// ---------------------------------------------------------------------------

function parseRtpPacket(msg) {
  if (!msg || msg.length < 12) {
    return null;
  }
  const version = (msg[0] >> 6) & 0x03;
  if (version !== 2) {
    return null;
  }
  const hasPadding = (msg[0] & 0x20) !== 0;
  const hasExtension = (msg[0] & 0x10) !== 0;
  const csrcCount = msg[0] & 0x0f;
  let payloadOffset = 12 + csrcCount * 4;
  if (hasExtension) {
    if (msg.length < payloadOffset + 4) {
      return null;
    }
    const extWords = msg.readUInt16BE(payloadOffset + 2);
    payloadOffset += 4 + extWords * 4;
  }
  if (payloadOffset >= msg.length) {
    return null;
  }
  let payloadEnd = msg.length;
  if (hasPadding) {
    const padLength = msg[payloadEnd - 1];
    if (padLength > 0 && payloadEnd - padLength > payloadOffset) {
      payloadEnd -= padLength;
    }
  }
  return {
    payloadType: msg[1] & 0x7f,
    marker: (msg[1] & 0x80) !== 0,
    sequence: msg.readUInt16BE(2),
    timestamp: msg.readUInt32BE(4),
    ssrc: msg.readUInt32BE(8),
    payload: msg.subarray(payloadOffset, payloadEnd),
  };
}

function buildRtpPacket(sequence, timestamp, ssrc, payload) {
  const header = Buffer.allocUnsafe(12);
  header[0] = 0x80; // V=2, P=0, X=0, CC=0
  header[1] = 0x00; // M=0, PT=0 (PCMU/ulaw)
  header.writeUInt16BE(sequence & 0xffff, 2);
  header.writeUInt32BE(timestamp >>> 0, 4);
  header.writeUInt32BE(ssrc >>> 0, 8);
  return Buffer.concat([header, payload]);
}

// ---------------------------------------------------------------------------
// Состояние процессов
// ---------------------------------------------------------------------------

let ariWs = null;
let reconnectTimer = null;
let ariBackoffMs = 1000;
let shuttingDown = false;

const sessions = new Map(); // channelId -> session
const allocatedUdpPorts = new Set();

// ---------------------------------------------------------------------------
// ARI REST + WebSocket
// ---------------------------------------------------------------------------

function basicAuthHeader() {
  return `Basic ${Buffer.from(`${config.ariUsername}:${config.ariPassword}`).toString("base64")}`;
}

async function ariRequest(method, path, options = {}) {
  const { query, body, timeoutMs = 10000 } = options;
  const url = new URL(`${config.ariUrl}${path}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null) {
        url.searchParams.set(key, String(value));
      }
    }
  }
  const headers = { Authorization: basicAuthHeader() };
  const init = {
    method,
    headers,
    signal: AbortSignal.timeout(timeoutMs),
  };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const response = await fetch(url, init);
  const text = await response.text();
  if (!response.ok) {
    const err = new Error(`ARI ${method} ${path} -> HTTP ${response.status}`);
    err.status = response.status;
    err.body = text.slice(0, 500);
    throw err;
  }
  if (!text) {
    return null;
  }
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

async function getChannelVariable(channelId, variableName) {
  try {
    const data = await ariRequest(
      "GET",
      `/channels/${encodeURIComponent(channelId)}/variable`,
      { query: { variable: variableName } },
    );
    if (data && typeof data === "object" && data.value !== undefined && data.value !== null) {
      return String(data.value);
    }
    return "";
  } catch (err) {
    if (err.status !== 404) {
      logWarn(`Не удалось прочитать ${variableName} канала ${channelId}: ${err.message}`);
    }
    return "";
  }
}

async function readChannelVariables(channelId) {
  const entries = await Promise.all(
    CHANNEL_VARIABLES.map(async (name) => [name, await getChannelVariable(channelId, name)]),
  );
  return Object.fromEntries(entries);
}

function openWebSocket(url, headers) {
  const headerKeys = headers ? Object.keys(headers) : [];
  if (headerKeys.length > 0) {
    try {
      return new WebSocket(url, { headers });
    } catch (err) {
      logWarn(`WebSocket не принял параметр headers (${err.message}), пробуем без них`);
    }
  }
  return new WebSocket(url);
}

function connectAri() {
  if (shuttingDown) {
    return;
  }
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  let wsUrl;
  try {
    const url = new URL(`${config.ariUrl}/events`);
    if (url.protocol === "http:") {
      url.protocol = "ws:";
    } else if (url.protocol === "https:") {
      url.protocol = "wss:";
    }
    url.searchParams.set("app", config.stasisApp);
    // Outbound channels that never answer never enter Stasis.
    url.searchParams.set("subscribeAll", process.env.ZVONILKA_MOBILE === "1" ? "true" : "false");
    if (config.ariUsername || config.ariPassword) {
      url.searchParams.set("api_key", `${config.ariUsername}:${config.ariPassword}`);
    }
    wsUrl = url.toString();
  } catch (err) {
    logError(`Некорректный ASTERISK_ARI_URL (${config.ariUrl}): ${err.message}`);
    return;
  }

  let ws;
  try {
    ws = openWebSocket(wsUrl, { Authorization: basicAuthHeader() });
  } catch (err) {
    logError(`Ошибка создания ARI WebSocket: ${err.message}`);
    scheduleAriReconnect();
    return;
  }
  ariWs = ws;

  ws.addEventListener("open", () => {
    if (ariWs !== ws) {
      return;
    }
    ariBackoffMs = 1000;
    logInfo(`ARI WebSocket подключён: ${config.ariUrl} (app=${config.stasisApp})`);
  });

  ws.addEventListener("message", (event) => {
    handleAriEvent(event.data);
  });

  ws.addEventListener("error", (event) => {
    const detail = event && event.message ? event.message : "ошибка соединения";
    logWarn(`ARI WebSocket: ${detail}`);
  });

  ws.addEventListener("close", (event) => {
    if (ariWs === ws) {
      ariWs = null;
    }
    if (shuttingDown) {
      return;
    }
    logWarn(`ARI WebSocket закрыт (code=${event.code}). Переподключение...`);
    scheduleAriReconnect();
  });
}

function scheduleAriReconnect() {
  if (shuttingDown || reconnectTimer) {
    return;
  }
  const delayMs = ariBackoffMs;
  ariBackoffMs = Math.min(ariBackoffMs * 2, 30000);
  logInfo(`Повторное подключение к ARI через ${delayMs} мс`);
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connectAri();
  }, delayMs);
}

function handleAriEvent(rawData) {
  let event;
  try {
    const text =
      typeof rawData === "string" ? rawData : Buffer.from(rawData).toString("utf8");
    event = JSON.parse(text);
  } catch (err) {
    logWarn(`Не удалось разобрать событие ARI: ${err.message}`);
    return;
  }
  if (!event || typeof event.type !== "string") {
    return;
  }
  switch (event.type) {
    case "StasisStart":
      void handleStasisStart(event).catch((err) => {
        logError(`StasisStart: ${err && err.stack ? err.stack : err}`);
      });
      break;
    case "ChannelStateChange": {
      const channelId = event.channel && event.channel.id;
      if (!channelId || isMediaChannelId(channelId)) {
        return;
      }
      const session = sessions.get(channelId);
      if (!session || session.cleaned) {
        return;
      }
      const state = String((event.channel && event.channel.state) || "");
      session.lastKnownState = state;
      if (session.setupDone) {
        applyChannelState(session, state);
      }
      break;
    }
    case "ChannelDestroyed":
      void handleChannelDestroyed(event).catch((err) => {
        logError(`ChannelDestroyed: ${err && err.stack ? err.stack : err}`);
      });
      break;
    default:
      break;
  }
}

function isMediaChannelId(channelId) {
  return String(channelId || "").startsWith(MEDIA_CHANNEL_PREFIX);
}

// ---------------------------------------------------------------------------
// Сессия звонка
// ---------------------------------------------------------------------------

function createSession(channel, args) {
  const channelId = String(channel.id);
  const callerNumber =
    (channel.caller && (channel.caller.number || channel.caller.id)) || "";
  const attemptFromArgs = Array.isArray(args) && args[0] ? String(args[0]).trim() : "";
  const campaignFromArgs = Array.isArray(args) && args[1] ? String(args[1]).trim() : "";
  return {
    channelId,
    channelName: String(channel.name || channelId),
    attemptId: attemptFromArgs || channelId,
    campaignId: campaignFromArgs || DEFAULT_CAMPAIGN_ID,
    to: String(callerNumber || ""),
    callerId: String(callerNumber || ""),
    webhookUrl: `${config.backendBaseUrl}/api/webhooks/asterisk/call-event`,
    toolProxyUrl: `${config.backendBaseUrl}/api/tools/execute`,
    agentId: config.defaultAgentId,
    silenceHangupSeconds: 8,
    dynamicVariables: buildDynamicVariables({}),
    transcript: [],
    sentEventIds: new Set(),
    webhookChain: Promise.resolve(),
    answered: false,
    terminalEventSent: false,
    cleaned: false,
    setupDone: false,
    lastKnownState: String(channel.state || "Down"),
    metadata: {},

    bridgeId: null,
    mediaChannelId: null,
    udp: null,
    udpPort: null,
    rtpRemote: null,
    receivedAudioBytes: 0,
    sentAgentBytes: 0,
    rtpSeq: Math.floor(Math.random() * 0xffff),
    rtpTimestamp: Math.floor(Math.random() * 0xffffffff) >>> 0,
    rtpSsrc: Math.floor(Math.random() * 0xffffffff) >>> 0,
    pumpTimer: null,
    audioState: {},
    prebufferTicks: 2,
    underruns: 0,
    playing: false,
    outboundChunks: [],
    outboundHeadOffset: 0,
    outboundBytes: 0,

    ws: null,
    wsOpen: false,
    wsConnecting: false,
    connectTimer: null,
    metadataReceived: false,
    userInputFormat: "pcm_16000",
    agentOutputFormat: "pcm_16000",
    interruptionCutoff: 0,
    elevenLabsConversationId: null,
    recordingUrl: null,
    pendingInbound: [],
    pendingInboundBytes: 0,

    startedAtMs: null,
    lastActivityAt: 0,
    silenceTimer: null,
  };
}

function applyChannelVariables(session, vars, args) {
  const get = (name) => {
    const value = vars[name];
    return typeof value === "string" ? value.trim() : "";
  };
  const argsAttempt = Array.isArray(args) && args[0] ? String(args[0]).trim() : "";
  const argsCampaign = Array.isArray(args) && args[1] ? String(args[1]).trim() : "";

  session.attemptId = get("ZVONILKA_ATTEMPT_ID") || argsAttempt || session.channelId;
  session.campaignId =
    get("ZVONILKA_CAMPAIGN_ID") || argsCampaign || DEFAULT_CAMPAIGN_ID;
  session.to =
    get("ZVONILKA_TO") || session.to || session.callerId || session.channelId;
  session.callerId = get("ZVONILKA_CALLER_ID") || session.callerId;
  session.agentId = get("ZVONILKA_ELEVENLABS_AGENT_ID") || config.defaultAgentId;
  session.webhookUrl =
    get("ZVONILKA_WEBHOOK_URL") ||
    `${config.backendBaseUrl}/api/webhooks/asterisk/call-event`;
  session.toolProxyUrl =
    get("ZVONILKA_TOOL_PROXY_URL") ||
    `${config.backendBaseUrl}/api/tools/execute`;

  const silenceRaw = get("ZVONILKA_SILENCE_HANGUP_SECONDS");
  const silenceParsed = silenceRaw ? Number(silenceRaw) : 8;
  session.silenceHangupSeconds =
    Number.isFinite(silenceParsed) && silenceParsed >= 0 ? silenceParsed : 8;

  const supplierName = get("ZVONILKA_SUPPLIER_NAME");
  session.dynamicVariables = buildDynamicVariables({
    to: session.to,
    supplierName,
    supplierNameTts: get("ZVONILKA_SUPPLIER_NAME_TTS"),
    supplierGreetingTts: get("ZVONILKA_SUPPLIER_GREETING_TTS"),
    leadSource: get("ZVONILKA_LEAD_SOURCE"),
    callbackCrop: get("ZVONILKA_CALLBACK_CROP"),
    callbackCropSpoken: get("ZVONILKA_CALLBACK_CROP_SPOKEN"),
    previousTouchesSummary: get("ZVONILKA_PREVIOUS_TOUCHES_SUMMARY"),
  });
}

function buildDynamicVariables(raw) {
  const supplierName = raw.supplierName || "сельхозпредприятие";
  const supplierGreetingTts =
    raw.supplierGreetingTts ||
    (raw.supplierName && raw.supplierName !== "сельхозпредприятие"
      ? `Это ${raw.supplierName}?`
      : "Удобно сейчас говорить? Я по закупке зерновых.");
  return {
    caller_phone: raw.to || "+79990000000",
    supplier_name: supplierName,
    supplier_name_tts: raw.supplierNameTts || supplierName,
    supplier_greeting_tts: supplierGreetingTts,
    lead_source: raw.leadSource || "неизвестен",
    callback_crop: raw.callbackCrop || "",
    callback_crop_spoken: raw.callbackCropSpoken || "",
    previous_touches_summary: raw.previousTouchesSummary || "первый звонок",
  };
}

async function handleStasisStart(event) {
  const channel = event.channel || {};
  const channelId = channel.id ? String(channel.id) : "";
  if (!channelId || isMediaChannelId(channelId)) {
    return;
  }
  if (sessions.has(channelId)) {
    return;
  }
  const args = Array.isArray(event.args) ? event.args : [];
  const session = createSession(channel, args);
  sessions.set(channelId, session);
  logInfo(`StasisStart: channel=${channelId}, state=${session.lastKnownState}`);

  try {
    const vars = await readChannelVariables(channelId);
    if (session.cleaned) {
      return;
    }
    applyChannelVariables(session, vars, args);
    logInfo(
      `Сессия ${session.attemptId}: to=${session.to}, campaign=${session.campaignId}, ` +
        `agent=${session.agentId || "НЕ ЗАДАН"}, silence=${session.silenceHangupSeconds}с`,
    );

    if (!session.agentId) {
      await failSession(session, "missing_parameters", {
        missing: "ZVONILKA_ELEVENLABS_AGENT_ID",
      });
      return;
    }

    const bridge = await ariRequest("POST", "/bridges", { query: { type: "mixing" } });
    session.bridgeId = bridge && bridge.id ? String(bridge.id) : null;
    if (!session.bridgeId) {
      throw new Error("ARI не вернул идентификатор созданного bridge");
    }
    if (session.cleaned) {
      await cleanupSession(session);
      return;
    }
    logInfo(`Сессия ${session.attemptId}: bridge=${session.bridgeId}`);

    await ariRequest(
      "POST",
      `/bridges/${encodeURIComponent(session.bridgeId)}/addChannel`,
      { query: { channel: channelId } },
    );
    if (session.cleaned) {
      await cleanupSession(session);
      return;
    }

    await setupExternalMedia(session);
    if (session.cleaned) {
      await cleanupSession(session);
      return;
    }

    session.setupDone = true;
    applyChannelState(session, session.lastKnownState);
  } catch (err) {
    logError(
      `Ошибка инициализации сессии ${session.attemptId}: ${err && err.message ? err.message : err}`,
    );
    await failSession(session, "bridge_setup_error", {
      detail: String(err && err.message ? err.message : err),
    });
  }
}

function applyChannelState(session, state) {
  if (!session || session.cleaned) {
    return;
  }
  if (state === "Ring" || state === "Ringing") {
    void sendCallEvent(session, "ringing", { metadata: { channel_state: state } });
    return;
  }
  if (state === "Up") {
    onCallAnswered(session);
  }
}

function onCallAnswered(session) {
  if (!session || session.cleaned || session.answered) {
    return;
  }
  session.answered = true;
  session.startedAtMs = Date.now();
  session.pendingInbound = [];
  session.pendingInboundBytes = 0;
  logInfo(`Звонок отвечен: ${session.channelId} (attempt=${session.attemptId})`);
  void sendCallEvent(session, "answered", {
    metadata: { elevenlabs_agent_id: session.agentId || null },
  });
  if (!session.ws && !session.wsConnecting) {
    void connectElevenLabs(session);
  }
}

// ---------------------------------------------------------------------------
// ExternalMedia: UDP-сокет и RTP-поток
// ---------------------------------------------------------------------------

async function bindUdpSocket(startPort) {
  for (let offset = 0; offset < 200; offset += 1) {
    const port = startPort + offset;
    if (allocatedUdpPorts.has(port)) {
      continue;
    }
    const socket = dgram.createSocket("udp4");
    try {
      await new Promise((resolve, reject) => {
        const onError = (err) => {
          socket.removeListener("listening", onListening);
          reject(err);
        };
        const onListening = () => {
          socket.removeListener("error", onError);
          resolve();
        };
        socket.once("error", onError);
        socket.once("listening", onListening);
        socket.bind(port, config.externalMediaBindHost);
      });
    } catch (err) {
      try {
        socket.close();
      } catch {
        // ignore
      }
      if (err.code === "EADDRINUSE") {
        continue;
      }
      throw err;
    }
    allocatedUdpPorts.add(port);
    return { socket, port };
  }
  throw new Error(
    `Не удалось занять свободный UDP-порт в диапазоне ${startPort}-${startPort + 199}`,
  );
}

function releaseUdpPort(port) {
  if (port !== null && port !== undefined) {
    allocatedUdpPorts.delete(port);
  }
}

async function setupExternalMedia(session) {
  const bound = await bindUdpSocket(config.externalMediaPort);
  session.udp = bound.socket;
  session.udpPort = bound.port;
  if (session.cleaned) {
    try {
      session.udp.close();
    } catch {
      // ignore
    }
    releaseUdpPort(session.udpPort);
    return;
  }
  session.udp.on("message", (msg, rinfo) => handleRtpDatagram(session, msg, rinfo));
  session.udp.on("error", (err) => {
    if (!session.cleaned) {
      logWarn(`UDP сокет сессии ${session.attemptId}: ${err.message}`);
    }
  });

  const mediaChannelId = `${MEDIA_CHANNEL_PREFIX}${randomUUID()}`;
  session.mediaChannelId = mediaChannelId;
  const externalHost = `${config.externalMediaHost}:${session.udpPort}`;
  logInfo(
    `Сессия ${session.attemptId}: ExternalMedia ${mediaChannelId} -> ${externalHost} (ulaw/rtp)`,
  );

  await ariRequest("POST", "/channels/externalMedia", {
    query: {
      channelId: mediaChannelId,
      app: config.stasisApp,
      external_host: externalHost,
      format: "ulaw",
      encapsulation: "rtp",
      transport: "udp",
      connection_type: "client",
      direction: "both",
      data: session.channelId,
    },
  });
  if (session.cleaned) {
    await cleanupSession(session);
    return;
  }
  await ariRequest(
    "POST",
    `/bridges/${encodeURIComponent(session.bridgeId)}/addChannel`,
    { query: { channel: mediaChannelId } },
  );
}

function handleRtpDatagram(session, msg, rinfo) {
  if (session.cleaned) {
    return;
  }
  session.rtpRemote = { address: rinfo.address, port: rinfo.port };
  if (!session.pumpTimer) {
    startRtpPump(session);
  }
  const rtp = parseRtpPacket(msg);
  if (!rtp || rtp.payload.length === 0) {
    return;
  }
  const ulaw = Buffer.from(rtp.payload);
  session.receivedAudioBytes += ulaw.length;
  if (
    session.ws &&
    session.wsOpen &&
    session.metadataReceived &&
    session.ws.readyState === WebSocket.OPEN
  ) {
    sendUserAudioToElevenLabs(session, ulaw);
  } else if (session.pendingInboundBytes + ulaw.length <= MAX_PENDING_INBOUND_BYTES) {
    session.pendingInbound.push(ulaw);
    session.pendingInboundBytes += ulaw.length;
  }
}

function sendUserAudioToElevenLabs(session, ulawBytes) {
  if (!session.ws || session.ws.readyState !== WebSocket.OPEN) {
    return;
  }
  const chunk = encodeUserAudioForElevenLabs(ulawBytes, session.userInputFormat);
  if (!chunk) {
    return;
  }
  sendElevenLabsJson(session, { user_audio_chunk: chunk });
}

function flushPendingInbound(session) {
  if (!session.pendingInbound.length) {
    return;
  }
  const chunks = session.pendingInbound;
  session.pendingInbound = [];
  session.pendingInboundBytes = 0;
  for (const chunk of chunks) {
    if (session.cleaned || !session.ws || session.ws.readyState !== WebSocket.OPEN) {
      break;
    }
    sendUserAudioToElevenLabs(session, chunk);
  }
}

function startRtpPump(session) {
  if (session.pumpTimer || session.cleaned) {
    return;
  }
  let deadline = performance.now() + RTP_PUMP_INTERVAL_MS;
  function tick() {
    if (session.cleaned) return;
    pumpOutboundRtp(session);
    const now = performance.now();
    deadline += RTP_PUMP_INTERVAL_MS;
    if (deadline <= now) deadline = now + RTP_PUMP_INTERVAL_MS;
    session.pumpTimer = setTimeout(tick, Math.ceil(deadline - now)).unref();
  }
  session.pumpTimer = setTimeout(tick, RTP_PUMP_INTERVAL_MS).unref();
}

function pumpOutboundRtp(session) {
  if (session.cleaned || !session.rtpRemote) {
    return;
  }
  sendRtpPacket(session, nextRtpPayload(session));
}

function nextRtpPayload(session) {
  const frame = Buffer.alloc(RTP_PACKET_SAMPLES, ULAW_SILENCE_BYTE);
  if (session.outboundBytes > 0) {
    // At most 40 ms of look-ahead on start. Never hold a short final chunk indefinitely.
    if (session.prebufferTicks > 0 && session.outboundBytes < 3 * RTP_PACKET_SAMPLES) {
      session.prebufferTicks--;
      return frame;
    }
    session.prebufferTicks = 0;
    session.playing = true;
    const takeBytes = Math.min(RTP_PACKET_SAMPLES, session.outboundBytes);
    const payload = takeOutboundBytes(session, takeBytes);
    payload.copy(frame);
    session.sentAgentBytes += payload.length;
  } else if (session.playing) {
    session.underruns++;
    session.playing = false;
    session.prebufferTicks = 2;
  }
  return frame;
}

function takeOutboundBytes(session, count) {
  const parts = [];
  let remaining = count;
  while (remaining > 0 && session.outboundChunks.length > 0) {
    const head = session.outboundChunks[0];
    const available = head.length - session.outboundHeadOffset;
    if (available <= remaining) {
      parts.push(head.subarray(session.outboundHeadOffset));
      session.outboundChunks.shift();
      session.outboundHeadOffset = 0;
      remaining -= available;
    } else {
      parts.push(
        head.subarray(session.outboundHeadOffset, session.outboundHeadOffset + remaining),
      );
      session.outboundHeadOffset += remaining;
      remaining = 0;
    }
  }
  const taken = count - remaining;
  session.outboundBytes = Math.max(0, session.outboundBytes - taken);
  return parts.length > 0 ? Buffer.concat(parts) : null;
}

function sendRtpPacket(session, payload) {
  if (!session.udp || !session.rtpRemote) {
    return;
  }
  const packet = buildRtpPacket(
    session.rtpSeq,
    session.rtpTimestamp,
    session.rtpSsrc,
    payload,
  );
  session.rtpSeq = (session.rtpSeq + 1) & 0xffff;
  session.rtpTimestamp = (session.rtpTimestamp + payload.length) >>> 0;
  session.udp.send(
    packet,
    session.rtpRemote.port,
    session.rtpRemote.address,
    (err) => {
      if (err && !session.cleaned) {
        logWarn(`Отправка RTP сессии ${session.attemptId}: ${err.message}`);
      }
    },
  );
}

function enqueueOutboundUlaw(session, ulawBytes) {
  if (!ulawBytes || ulawBytes.length === 0) {
    return;
  }
  if (session.outboundBytes + ulawBytes.length > MAX_OUTBOUND_QUEUE_BYTES) {
    logWarn(
      `Очередь исходящего аудио сессии ${session.attemptId} переполнена, кадр отброшен`,
    );
    return;
  }
  session.outboundChunks.push(ulawBytes);
  session.outboundBytes += ulawBytes.length;
}

function clearOutboundQueue(session) {
  session.audioState = {};
  session.prebufferTicks = 2;
  session.playing = false;
  session.outboundChunks = [];
  session.outboundHeadOffset = 0;
  session.outboundBytes = 0;
}

// ---------------------------------------------------------------------------
// ElevenLabs Conversational AI WebSocket
// ---------------------------------------------------------------------------

async function getSignedConversationUrl(agentId, apiKey) {
  const url = `${ELEVENLABS_SIGNED_URL_API}?agent_id=${encodeURIComponent(agentId)}`;
  const response = await fetch(url, {
    headers: { "xi-api-key": apiKey },
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`HTTP ${response.status}: ${body.slice(0, 200)}`);
  }
  const data = await response.json();
  if (!data || typeof data.signed_url !== "string" || !data.signed_url) {
    throw new Error("ответ не содержит signed_url");
  }
  return data.signed_url;
}

function conversationInit(session) {
  // source_info.source is an ElevenLabs enum. Custom bridge names cause close 1008.
  return {
    type: "conversation_initiation_client_data",
    dynamic_variables: session.dynamicVariables,
    user_id: session.attemptId,
  };
}

// A single-use URL for a known agent can be fetched while the phone rings.
let preparedUrl = null;
function prepareDefaultAgent() {
  if (!config.defaultAgentId || !config.elevenLabsApiKey) return;
  const entry = { expires: performance.now() + 60000 };
  entry.url = getSignedConversationUrl(config.defaultAgentId, config.elevenLabsApiKey)
    .catch(() => null);
  preparedUrl = entry;
  setTimeout(() => {
    if (preparedUrl === entry) preparedUrl = null;
  }, 60000).unref();
}

async function connectElevenLabs(session) {
  if (session.cleaned || session.ws || session.wsConnecting || !session.agentId) {
    return;
  }
  session.wsConnecting = true;

  let wsUrl = null;
  let headers = {};
  if (config.elevenLabsApiKey) {
    try {
      if (session.agentId === config.defaultAgentId && preparedUrl && performance.now() < preparedUrl.expires) {
        const entry = preparedUrl;
        preparedUrl = null;
        wsUrl = await entry.url;
      }
      if (!wsUrl) wsUrl = await getSignedConversationUrl(session.agentId, config.elevenLabsApiKey);
    } catch (err) {
      logWarn(
        `Сессия ${session.attemptId}: не удалось получить signed URL ElevenLabs (${err.message}); ` +
          "пробуем прямое подключение с xi-api-key",
      );
    }
  } else {
    logWarn(
      `Сессия ${session.attemptId}: ELEVENLABS_API_KEY не задан — пробуем публичного агента`,
    );
  }
  if (session.cleaned) {
    session.wsConnecting = false;
    return;
  }
  if (!wsUrl) {
    wsUrl = `${ELEVENLABS_WS_URL}?agent_id=${encodeURIComponent(session.agentId)}`;
    if (config.elevenLabsApiKey) {
      headers = { "xi-api-key": config.elevenLabsApiKey };
    }
  }

  let ws;
  try {
    ws = openWebSocket(wsUrl, headers);
  } catch (err) {
    session.wsConnecting = false;
    logError(`Сессия ${session.attemptId}: WebSocket ElevenLabs не создан: ${err.message}`);
    await failSession(session, "elevenlabs_connect_error", { detail: err.message });
    return;
  }
  session.wsConnecting = false;
  session.ws = ws;
  logInfo(
    `Сессия ${session.attemptId}: подключаемся к ElevenLabs (agent_id=${session.agentId})...`,
  );

  session.connectTimer = setTimeout(() => {
    if (!session.wsOpen && !session.cleaned) {
      void failSession(session, "elevenlabs_connect_timeout", {
        timeout_ms: WS_CONNECT_TIMEOUT_MS,
      });
    }
  }, WS_CONNECT_TIMEOUT_MS);
  if (typeof session.connectTimer.unref === "function") {
    session.connectTimer.unref();
  }

  ws.addEventListener("open", () => {
    if (session.cleaned || session.ws !== ws) {
      try {
        ws.close();
      } catch {
        // ignore
      }
      return;
    }
    clearTimeout(session.connectTimer);
    session.connectTimer = null;
    session.wsOpen = true;
    logInfo(`Сессия ${session.attemptId}: ElevenLabs WebSocket открыт`);
    sendElevenLabsJson(session, conversationInit(session));
    startSilenceWatchdog(session);
  });

  ws.addEventListener("message", (event) => {
    handleElevenLabsMessage(session, event.data);
  });

  ws.addEventListener("error", (event) => {
    if (session.cleaned) {
      return;
    }
    const detail =
      (event && event.message) ||
      (event && event.error && event.error.message) ||
      "ошибка WebSocket";
    logWarn(`Сессия ${session.attemptId}: ElevenLabs WS: ${detail}`);
  });

  ws.addEventListener("close", (event) => {
    handleElevenLabsClose(session, event);
  });
}

function sendElevenLabsJson(session, payload) {
  if (!session.ws || session.ws.readyState !== WebSocket.OPEN) {
    return;
  }
  try {
    session.ws.send(JSON.stringify(payload));
  } catch (err) {
    logWarn(`Сессия ${session.attemptId}: отправка в ElevenLabs: ${err.message}`);
  }
}

function handleElevenLabsClose(session, event) {
  if (session.ws) {
    clearTimeout(session.connectTimer);
    session.connectTimer = null;
    session.wsOpen = false;
    session.ws = null;
  }
  if (session.cleaned || session.terminalEventSent) {
    return;
  }
  const code = event ? event.code : 0;
  const reason = event && event.reason ? String(event.reason) : "";
  logInfo(
    `Сессия ${session.attemptId}: ElevenLabs WebSocket закрыт (code=${code}, reason=${reason || "-"})`,
  );
  if (!session.answered) {
    return;
  }
  if (code === 1000) {
    // Штатное закрытие со стороны агента (end_call) — завершаем звонок как completed.
    void endSessionByAgent(session);
    return;
  }
  void failSession(session, "elevenlabs_ws_closed", {
    ws_code: code,
    ws_reason: reason || null,
  });
}

function handleElevenLabsMessage(session, rawData) {
  if (session.cleaned) {
    return;
  }
  let event;
  try {
    const text =
      typeof rawData === "string" ? rawData : Buffer.from(rawData).toString("utf8");
    event = JSON.parse(text);
  } catch (err) {
    logWarn(`Сессия ${session.attemptId}: некорректное сообщение ElevenLabs: ${err.message}`);
    return;
  }
  if (!event || typeof event.type !== "string") {
    return;
  }

  switch (event.type) {
    case "conversation_initiation_metadata": {
      const meta = event.conversation_initiation_metadata_event || {};
      if (meta.conversation_id) {
        session.elevenLabsConversationId = String(meta.conversation_id);
      }
      if (meta.user_input_audio_format) {
        session.userInputFormat = String(meta.user_input_audio_format);
      }
      if (meta.agent_output_audio_format) {
        session.agentOutputFormat = String(meta.agent_output_audio_format);
      }
      session.metadataReceived = true;
      logInfo(
        `Сессия ${session.attemptId}: ElevenLabs conversation=${session.elevenLabsConversationId || "-"}, ` +
          `in=${session.userInputFormat}, out=${session.agentOutputFormat}`,
      );
      flushPendingInbound(session);
      break;
    }
    case "ping": {
      const ping = event.ping_event || {};
      if (ping.event_id !== undefined) {
        sendElevenLabsJson(session, { type: "pong", event_id: ping.event_id });
      }
      break;
    }
    case "audio": {
      const audio = event.audio_event || {};
      const eventId = Number(audio.event_id ?? event.event_id ?? 0);
      if (Number.isFinite(eventId) && eventId < session.interruptionCutoff) {
        break;
      }
      const ulaw = decodeAgentAudioForRtp(
        audio.audio_base_64,
        session.agentOutputFormat,
        session.audioState,
      );
      if (ulaw.length > 0) {
        enqueueOutboundUlaw(session, ulaw);
      }
      markActivity(session);
      break;
    }
    case "interruption": {
      clearOutboundQueue(session);
      const interruptionId = Number(
        (event.interruption_event && event.interruption_event.event_id) ??
          event.event_id ??
          0,
      );
      if (Number.isFinite(interruptionId) && interruptionId > session.interruptionCutoff) {
        session.interruptionCutoff = interruptionId;
      }
      logInfo(`Сессия ${session.attemptId}: barge-in — очередь RTP очищена`);
      markActivity(session);
      break;
    }
    case "user_transcript": {
      const text =
        (event.user_transcription_event && event.user_transcription_event.user_transcript) ??
        event.user_transcript ??
        "";
      if (text) {
        session.transcript.push({
          role: "user",
          text: String(text),
          timestamp_sec: nowOffsetSec(session),
        });
        logInfo(`Сессия ${session.attemptId}: [абонент] ${text}`);
        markActivity(session);
      }
      break;
    }
    case "agent_response": {
      const text =
        (event.agent_response_event && event.agent_response_event.agent_response) ??
        event.agent_response ??
        "";
      if (text) {
        session.transcript.push({
          role: "agent",
          text: String(text),
          timestamp_sec: nowOffsetSec(session),
        });
        logInfo(`Сессия ${session.attemptId}: [агент] ${text}`);
        markActivity(session);
      }
      break;
    }
    case "agent_response_correction": {
      const correction = event.agent_response_correction_event || {};
      const corrected = correction.corrected_agent_response;
      if (corrected) {
        for (let i = session.transcript.length - 1; i >= 0; i -= 1) {
          if (session.transcript[i].role === "agent") {
            session.transcript[i].text = String(corrected);
            break;
          }
        }
      }
      break;
    }
    case "client_tool_call": {
      const toolCall = event.client_tool_call || {};
      void handleClientToolCall(session, toolCall);
      break;
    }
    case "error": {
      const errorEvent = event.error_event || {};
      logWarn(
        `Сессия ${session.attemptId}: ошибка ElevenLabs ${errorEvent.error_name || ""} ` +
          `${errorEvent.code || ""} ${errorEvent.message || ""}`.trim(),
      );
      break;
    }
    default:
      break;
  }
}

async function handleClientToolCall(session, toolCall) {
  if (session.cleaned) {
    return;
  }
  markActivity(session);
  const toolName = toolCall.tool_name || toolCall.name || "";
  const toolCallId = toolCall.tool_call_id || "";
  const parameters =
    toolCall.parameters && typeof toolCall.parameters === "object"
      ? toolCall.parameters
      : {};
  logInfo(
    `Сессия ${session.attemptId}: client_tool_call ${toolName || "(без имени)"} ` +
      `(id=${toolCallId || "-"})`,
  );

  let resultText = "Инструмент недоступен.";
  let isError = true;
  if (session.toolProxyUrl && toolName) {
    try {
      const response = await fetch(session.toolProxyUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          attempt_id: session.attemptId,
          campaign_id: session.campaignId || DEFAULT_CAMPAIGN_ID,
          tool_name: toolName,
          parameters,
        }),
        signal: AbortSignal.timeout(TOOL_PROXY_TIMEOUT_MS),
      });
      if (!response.ok) {
        const body = await response.text();
        throw new Error(`HTTP ${response.status}: ${body.slice(0, 200)}`);
      }
      const rawBody = (await response.json()) || {};
      resultText = rawBody.agent_text || JSON.stringify(rawBody.result ?? rawBody);
      isError = false;
    } catch (err) {
      logWarn(
        `Сессия ${session.attemptId}: прокси инструмента ${toolName} не ответил: ${err.message}`,
      );
      resultText = "TIMEOUT: Внешний сервис не ответил за 3 секунды.";
      isError = true;
    }
  }

  if (!session.cleaned && toolCallId) {
    sendElevenLabsJson(session, {
      type: "client_tool_result",
      tool_call_id: toolCallId,
      result: String(resultText),
      is_error: isError,
    });
  }
  markActivity(session);
}

// ---------------------------------------------------------------------------
// Таймер тишины
// ---------------------------------------------------------------------------

function nowOffsetSec(session) {
  const base = session.startedAtMs || Date.now();
  return Math.max(0, Math.round((Date.now() - base) / 100) / 10);
}

function markActivity(session) {
  session.lastActivityAt = Date.now();
}

function startSilenceWatchdog(session) {
  if (!(session.silenceHangupSeconds > 0)) {
    return;
  }
  session.lastActivityAt = Date.now();
  scheduleSilenceTimer(session);
}

function scheduleSilenceTimer(session) {
  clearTimeout(session.silenceTimer);
  if (session.cleaned || session.terminalEventSent) {
    return;
  }
  const timeoutMs = session.silenceHangupSeconds * 1000;
  const elapsed = Date.now() - session.lastActivityAt;
  const remaining = Math.max(100, timeoutMs - elapsed);
  session.silenceTimer = setTimeout(() => {
    session.silenceTimer = null;
    if (session.cleaned || session.terminalEventSent) {
      return;
    }
    if (Date.now() - session.lastActivityAt < timeoutMs - 100) {
      scheduleSilenceTimer(session);
      return;
    }
    void handleSilenceTimeout(session);
  }, remaining);
  if (typeof session.silenceTimer.unref === "function") {
    session.silenceTimer.unref();
  }
}

async function handleSilenceTimeout(session) {
  if (session.cleaned || session.terminalEventSent) {
    return;
  }
  session.terminalEventSent = true;
  const hasUserSpeech =
    Array.isArray(session.transcript) &&
    session.transcript.some((turn) => turn && turn.role === "user" && String(turn.text || "").trim());
  const eventType = hasUserSpeech ? "completed" : "silence_timeout";
  logInfo(
    `Сессия ${session.attemptId}: тишина ${session.silenceHangupSeconds}с — завершаем звонок (${eventType})`,
  );
  await sendCallEvent(session, eventType, {
    metadata: {
      silence_hangup_seconds: session.silenceHangupSeconds,
      ended_by: hasUserSpeech ? "silence_after_dialog" : "silence_timeout",
    },
  });
  await hangupChannel(session, "normal");
  await cleanupSession(session);
}

// ---------------------------------------------------------------------------
// Вебхуки и завершение звонка
// ---------------------------------------------------------------------------

function sendCallEvent(session, eventType, extra = {}) {
  if (!session.webhookUrl || !session.attemptId) {
    return Promise.resolve();
  }
  const suffix = extra.event_suffix ? `_${extra.event_suffix}` : "";
  const eventId = `evt_${session.attemptId}_${eventType}${suffix}`;
  if (session.sentEventIds.has(eventId)) {
    return session.webhookChain || Promise.resolve();
  }
  session.sentEventIds.add(eventId);
  const payload = {
    event_id: eventId,
    attempt_id: session.attemptId,
    campaign_id: session.campaignId || DEFAULT_CAMPAIGN_ID,
    event_type: eventType,
    phone: session.to || null,
    channel_id: session.channelId,
    cause: extra.cause ?? null,
    cause_txt: extra.cause_txt ?? null,
    elevenlabs_conversation_id: session.elevenLabsConversationId || null,
    recording_url: session.recordingUrl || null,
    transcript: session.transcript,
    metadata: { ...session.metadata, ...(extra.metadata || {}) },
  };
  const body = JSON.stringify(payload);
  const deliver = async () => {
    try {
      const response = await fetch(session.webhookUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        signal: AbortSignal.timeout(WEBHOOK_TIMEOUT_MS),
      });
      if (!response.ok) {
        const text = await response.text();
        logWarn(
          `Вебхук ${eventId} -> HTTP ${response.status}: ${text.slice(0, 200)}`,
        );
      }
    } catch (err) {
      logWarn(`Вебхук ${eventId} не доставлен: ${err.message}`);
    }
  };
  session.webhookChain = (session.webhookChain || Promise.resolve()).then(deliver);
  return session.webhookChain;
}

function mapIsdnCauseToEvent(cause, answered) {
  switch (cause) {
    case 17:
      return "busy";
    case 18:
    case 19:
      return "no_answer";
    case 21:
      return "rejected";
    case 16:
      return answered ? "completed" : "no_answer";
    default:
      return "failed";
  }
}

async function hangupChannel(session, reason = "normal") {
  try {
    await ariRequest("DELETE", `/channels/${encodeURIComponent(session.channelId)}`, {
      query: { reason },
    });
  } catch (err) {
    if (err.status !== 404) {
      logWarn(`Hangup канала ${session.channelId}: ${err.message}`);
    }
  }
}

function unansweredMobileEvent(event) {
  const channel = event.channel || {};
  const prefix = "ast-mobile-";
  if (!channel.id?.startsWith(prefix) || !channel.name?.startsWith("Mobile/galaxy-")) return null;
  const attempt = channel.id.slice(prefix.length);
  if (!attempt) return null;
  return {
    attempt, type: mapIsdnCauseToEvent(Number(event.cause), false),
  };
}

async function handleChannelDestroyed(event) {
  const channel = event.channel || {};
  const channelId = channel.id ? String(channel.id) : "";
  if (!channelId || isMediaChannelId(channelId)) {
    return;
  }
  const session = sessions.get(channelId);
  if (!session) {
    const early = unansweredMobileEvent(event);
    if (early && process.env.ZVONILKA_MOBILE === "1") {
      const pending = createSession(channel, [early.attempt]);
      await sendCallEvent(pending, early.type, { cause: event.cause });
    }
    return;
  }
  const rawCause = event.cause;
  const numericCause =
    rawCause === undefined || rawCause === null ? Number.NaN : Number(rawCause);
  const cause = Number.isFinite(numericCause) ? numericCause : null;
  const causeTxt =
    event.cause_txt || (cause !== null ? ISDN_CAUSE_TEXT[cause] || "" : "");
  const eventType = mapIsdnCauseToEvent(cause === null ? -1 : cause, session.answered);

  logInfo(
    `ChannelDestroyed: channel=${channelId}, attempt=${session.attemptId}, ` +
      `cause=${cause === null ? "-" : cause} (${causeTxt || "-"}), event=${eventType}`,
  );

  if (!session.terminalEventSent) {
    session.terminalEventSent = true;
    const durationSec = session.startedAtMs
      ? Math.round((Date.now() - session.startedAtMs) / 100) / 10
      : 0;
    await sendCallEvent(session, eventType, {
      cause,
      cause_txt: causeTxt || null,
      metadata: {
        channel_state: channel.state || null,
        duration_sec: durationSec,
      },
    });
  }
  await cleanupSession(session);
}

async function endSessionByAgent(session) {
  if (session.cleaned || session.terminalEventSent) {
    return;
  }
  session.terminalEventSent = true;
  logInfo(`Сессия ${session.attemptId}: агент завершил разговор (end_call)`);
  await sendCallEvent(session, "completed", {
    metadata: { ended_by: "agent_end_call" },
  });
  await hangupChannel(session, "normal");
  await cleanupSession(session);
}

async function failSession(session, reason, metadata = {}) {
  if (!session || session.cleaned || session.terminalEventSent) {
    return;
  }
  session.terminalEventSent = true;
  logError(`Сессия ${session.attemptId}: сбой (${reason})`);
  await sendCallEvent(session, "failed", {
    metadata: { reason, ...metadata },
  });
  await hangupChannel(session, "normal");
  await cleanupSession(session);
}

async function cleanupSession(session) {
  if (!session) {
    return;
  }
  const wasCleaned = session.cleaned;
  session.cleaned = true;
  sessions.delete(session.channelId);
  clearTimeout(session.silenceTimer);
  session.silenceTimer = null;
  clearTimeout(session.connectTimer);
  session.connectTimer = null;
  if (session.pumpTimer) {
    clearTimeout(session.pumpTimer);
    session.pumpTimer = null;
  }
  if (session.ws) {
    const ws = session.ws;
    session.ws = null;
    session.wsOpen = false;
    try {
      ws.close(1000, "call ended");
    } catch {
      // ignore
    }
  }
  if (session.udp) {
    const socket = session.udp;
    session.udp = null;
    try {
      socket.close();
    } catch {
      // ignore
    }
  }
  releaseUdpPort(session.udpPort);
  session.udpPort = null;
  if (session.mediaChannelId) {
    const mediaId = session.mediaChannelId;
    session.mediaChannelId = null;
    try {
      await ariRequest("DELETE", `/channels/${encodeURIComponent(mediaId)}`);
    } catch (err) {
      if (err.status !== 404) {
        logWarn(`Удаление ExternalMedia ${mediaId}: ${err.message}`);
      }
    }
  }
  if (session.bridgeId) {
    const bridgeId = session.bridgeId;
    session.bridgeId = null;
    try {
      await ariRequest("DELETE", `/bridges/${encodeURIComponent(bridgeId)}`);
    } catch (err) {
      if (err.status !== 404) {
        logWarn(`Удаление bridge ${bridgeId}: ${err.message}`);
      }
    }
  }
  if (!wasCleaned) {
    logInfo(
      `RTP ${session.attemptId}: received=${session.receivedAudioBytes} bytes, ` +
        `agent=${session.sentAgentBytes} bytes (ulaw), queueEmpty=${session.underruns}`,
    );
    logInfo(`Сессия ${session.attemptId}: ресурсы освобождены`);
  }
}

// ---------------------------------------------------------------------------
// Запуск и завершение
// ---------------------------------------------------------------------------

async function shutdown(signal) {
  if (shuttingDown) {
    return;
  }
  shuttingDown = true;
  logInfo(`Получен сигнал ${signal}, завершаем работу...`);
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  if (ariWs) {
    const ws = ariWs;
    ariWs = null;
    try {
      ws.close();
    } catch {
      // ignore
    }
  }
  const active = Array.from(sessions.values());
  await Promise.allSettled(
    active.map(async (session) => {
      await hangupChannel(session, "normal");
      await cleanupSession(session);
    }),
  );
  process.exit(0);
}

function main() {
  if (typeof WebSocket === "undefined" || typeof fetch === "undefined") {
    logError("Требуется Node.js 22+ (встроенные WebSocket и fetch).");
    process.exit(1);
  }
  logInfo("Запуск моста Asterisk ARI <-> ElevenLabs (Zvonilka)");
  logInfo(`ARI: ${config.ariUrl} (app=${config.stasisApp}, user=${config.ariUsername})`);
  logInfo(`Бэкенд Zvonilka: ${config.backendBaseUrl}`);
  logInfo(
    `ExternalMedia UDP: ${config.externalMediaHost}:${config.externalMediaPort} ` +
      `(bind=${config.externalMediaBindHost})`,
  );
  if (!config.ariPassword) {
    logWarn("ASTERISK_ARI_PASSWORD не задан — проверьте раздел [zvonilka] в ari.conf.");
  }
  if (!config.elevenLabsApiKey) {
    logWarn("ELEVENLABS_API_KEY не задан — агент ElevenLabs должен быть публичным.");
  }

  prepareDefaultAgent();
  process.on("SIGINT", () => {
    void shutdown("SIGINT");
  });
  process.on("SIGTERM", () => {
    void shutdown("SIGTERM");
  });
  process.on("unhandledRejection", (reason) => {
    logError(
      `unhandledRejection: ${reason && reason.stack ? reason.stack : String(reason)}`,
    );
  });
  process.on("uncaughtException", (err) => {
    logError(`uncaughtException: ${err && err.stack ? err.stack : String(err)}`);
  });

  connectAri();
}

if (IS_MAIN) {
  main();
}

module.exports = {
  config,
  loadConfig,
  buildDynamicVariables,
  conversationInit,
  mapIsdnCauseToEvent,
  unansweredMobileEvent,
  ulawToPcm16,
  pcm16ToUlaw,
  encodeUserAudioForElevenLabs,
  decodeAgentAudioForRtp,
  nextRtpPayload,
  enqueueOutboundUlaw,
  clearOutboundQueue,
  parseAudioFormat,
  parseRtpPacket,
  buildRtpPacket,
  ISDN_CAUSE_TEXT,
  CHANNEL_VARIABLES,
  setLogger(fn) {
    logFn = typeof fn === "function" ? fn : defaultLogFn;
  },
};
