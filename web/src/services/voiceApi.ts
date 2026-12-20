import type { CampaignConfig, Delivery } from "@/entities/voice";

export type Payload = Record<string, unknown>;
export const isObject = (value: unknown): value is Payload =>
  !!value && typeof value === "object" && !Array.isArray(value);
const env = (import.meta as ImportMeta & { env: Record<string, string> }).env;
const base = (env.VITE_API_BASE_URL || "/api").replace(/\/+$/, "");
const endpoint = new URL(base, location.origin);
const secure =
  endpoint.protocol === "https:" ||
  (endpoint.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(endpoint.hostname));
export const hasSecureApi =
  secure && !endpoint.username && !endpoint.password && !endpoint.search && !endpoint.hash;
export const unavailable = "Сервер Voice AI недоступен. Проверьте подключение к API.";
export class VoiceApiError extends Error {}
export const explain = (e: unknown) => (e instanceof VoiceApiError ? e.message : unavailable);

async function request(
  path: string,
  method = "GET",
  body?: Payload,
  signal?: AbortSignal,
): Promise<unknown> {
  if (!hasSecureApi) throw new VoiceApiError("Для API нужен HTTPS или локальный адрес разработки.");
  const timeout = AbortSignal.timeout(20000);
  const response = await fetch(endpoint.href + path, {
    method,
    cache: "no-store",
    credentials: "include",
    redirect: "error",
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    if ([401, 403].includes(response.status))
      throw new VoiceApiError("Нет доступа к API. Проверьте авторизацию и права.");
    if ([400, 422].includes(response.status))
      throw new VoiceApiError("Сервер отклонил параметры. Проверьте заполненные поля.");
    if (response.status === 404)
      throw new VoiceApiError("Ресурс не найден. Проверьте адрес API и идентификатор.");
    throw new VoiceApiError("Ошибка сервера HTTP " + response.status);
  }
  if (response.status === 204) return null;
  if (!response.headers.get("content-type")?.includes("json")) throw new VoiceApiError(unavailable);
  const result: unknown = await response.json();
  if (
    isObject(result) &&
    (result.ok === false ||
      result.success === false ||
      ["error", "failed"].includes(String(result.status)))
  )
    throw new VoiceApiError("Сервер не подтвердил операцию. Проверьте параметры подключения.");
  return result;
}

const isSecretKey = (key: string) =>
  key.endsWith("_api_key") || key.endsWith("_password");
export async function readCredentials(signal?: AbortSignal) {
  const result = await request("/system/credentials", "GET", undefined, signal);
  if (!isObject(result)) throw new VoiceApiError(unavailable);
  const source = isObject(result.credentials) ? result.credentials : result;
  const safe = Object.fromEntries(Object.entries(source).filter(([key]) => !isSecretKey(key)));
  for (const [key,value] of Object.entries(source)) {
    if (isSecretKey(key) && (value === null || value === "" || value === false)) safe[key+"_configured"]=false;
  }
  return safe;
}
export async function saveCredentials(values: Payload) {
  await request("/system/credentials", "PUT", values);
}
export async function checkConnection(provider?: "voximplant_ru" | "asterisk") {
  const qs = provider ? `?provider=${encodeURIComponent(provider)}` : "";
  const result = await request(`/telephony/connect${qs}`, "POST", {});
  if (
    !isObject(result) ||
    result.connected === false ||
    result.status === "disconnected" ||
    !(
      result.connected === true ||
      result.ok === true ||
      result.success === true ||
      ["connected", "ok", "success"].includes(String(result.status))
    )
  )
    throw new VoiceApiError(
      "АТС не подтвердила подключение. Проверьте аккаунт и правило маршрутизации.",
    );
}
export const isPhone = (s: string) => /^\+[1-9]\d{6,14}$/.test(s);
export const isSipExtension = (s: string) => /^\d{2,15}$/.test(s);
export async function callerIds(
  signal?: AbortSignal,
  provider?: "voximplant_ru" | "asterisk",
) {
  const qs = provider ? `?provider=${encodeURIComponent(provider)}` : "";
  const result = await request(`/telephony/caller-ids${qs}`, "GET", undefined, signal);
  const list = isObject(result) ? (result.caller_ids ?? result.numbers ?? result.items) : result;
  if (!Array.isArray(list)) throw new VoiceApiError("Не удалось прочитать список номеров АТС.");
  const numbers = list
    .map((n) => (isObject(n) ? (n.caller_id ?? n.number ?? n.phone_number) : n))
    .filter(
      (v): v is string =>
        typeof v === "string" &&
        (isPhone(v) || (provider === "asterisk" && isSipExtension(v))),
    );
  if (list.length && !numbers.length)
    throw new VoiceApiError(
      provider === "asterisk"
        ? "АТС не вернула номеров или SIP-расширений."
        : "АТС не вернула номеров в формате E.164.",
    );
  return [...new Set(numbers)];
}
export interface WebrtcSessionFull {
  token: string;
  attempt_id?: string;
  campaign_id?: string;
  dynamic_variables?: Record<string, string>;
  registered_client_tools?: string[];
}
export async function webrtcSessionFull(
  campaign: string,
  signal: AbortSignal,
): Promise<WebrtcSessionFull> {
  const data = await request("/calls/webrtc-session", "POST", { campaign_id: campaign }, signal);
  const token = isObject(data) && (data.conversation_token ?? data.conversationToken ?? data.token);
  if (typeof token !== "string" || !token.trim())
    throw new VoiceApiError("Сервер не вернул токен WebRTC.");
  return {
    token,
    attempt_id: isObject(data) && typeof data.attempt_id === "string" ? data.attempt_id : undefined,
    campaign_id: isObject(data) && typeof data.campaign_id === "string" ? data.campaign_id : campaign,
    dynamic_variables:
      isObject(data) && isObject(data.dynamic_variables)
        ? (data.dynamic_variables as Record<string, string>)
        : undefined,
    registered_client_tools:
      isObject(data) && Array.isArray(data.registered_client_tools)
        ? data.registered_client_tools.filter((x): x is string => typeof x === "string")
        : undefined,
  };
}
export async function webrtcSession(campaign: string, signal: AbortSignal) {
  const full = await webrtcSessionFull(campaign, signal);
  return full.token;
}
export async function hangup(
  callId: string,
  provider?: "voximplant_ru" | "asterisk",
) {
  const payload: Payload = { call_id: callId };
  if (provider) payload.provider = provider;
  const data = await request("/telephony/hangup", "POST", payload);
  if (data !== null && (!isObject(data) || data.hung_up === false))
    throw new VoiceApiError("Сброс не подтверждён.");
}
export function webAddress(text: string, allowLocal = false) {
  try {
    const url = new URL(text);
    return (
      !url.username &&
      !url.password &&
      !url.hash &&
      (url.protocol === "https:" || (allowLocal && url.protocol === "http:"))
    );
  } catch {
    return false;
  }
}

export function delivery(c: CampaignConfig, defaultNumber: string): Delivery {
  const mobile = c.profile === "asterisk_mobile" || c.telephonyProvider === "asterisk_mobile";
  return {
    provider: mobile ? "asterisk_mobile" :
      c.telephonyProvider === "asterisk" || c.profile === "asterisk"
        ? "asterisk"
        : "voximplant_ru",
    caller_id: mobile ? "" : c.number || defaultNumber,
    timezone: c.zone,
    work_window_start: c.start,
    work_window_end: c.end,
    max_retries: Math.max(0, c.attempts - 1),
    retry_interval_minutes: c.interval,
    silence_hangup_seconds: c.silenceSeconds ?? 8,
    post_call_webhook_url: c.postCallWebhook?.trim() || null,
    concurrency: mobile ? 1 : c.parallel,
  };
}

// The handoff describes campaign.delivery but does not specify a campaign
// write route. Enable remote changes only for a configured partial-update API.
const campaignPath = env.VITE_CAMPAIGN_PATCH_PATH || "/campaigns/{id}";
export const canSyncDelivery = /^\/[\w/-]+\/\{id\}$/.test(campaignPath);
export async function syncDelivery(id: string, settings: Delivery) {
  if (!canSyncDelivery || !id.trim() || [".", ".."].includes(id.trim()))
    throw new VoiceApiError("Проверьте ID кампании и адрес API.");
  await request(campaignPath.replace("{id}", encodeURIComponent(id.trim())), "PATCH", {
    delivery: settings,
  });
}
