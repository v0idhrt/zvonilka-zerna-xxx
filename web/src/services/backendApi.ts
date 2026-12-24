import type { DB } from "@/entities/model";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export interface HealthStatus {
  status: string;
  elevenlabs_configured: boolean;
  elevenlabs_voice_id: string;
  elevenlabs_llm_model: string;
  elevenlabs_tts_model: string;
  elevenlabs_tts_speed: number;
  elevenlabs_bg_sound: string;
  elevenlabs_bg_volume: number;
  elevenlabs_filter_preset: string;
  voximplant_configured: boolean;
  asterisk_configured?: boolean;
  telephony_provider?: string;
  postcall_llm_configured: boolean;
  telegram_configured: boolean;
  whatsapp_configured: boolean;
  email_configured: boolean;
}

export interface CredentialsPayload {
  elevenlabs_api_key?: string;
  elevenlabs_voice_id?: string;
  elevenlabs_llm_model?: string;
  elevenlabs_tts_model?: string;
  elevenlabs_tts_speed?: number;
  elevenlabs_tts_stability?: number;
  elevenlabs_bg_sound?: string;
  elevenlabs_bg_volume?: number;
  elevenlabs_filter_preset?: string;
  elevenlabs_room_reverb?: string;
  voximplant_account_id?: string;
  voximplant_api_key?: string;
  voximplant_application_id?: string;
  voximplant_rule_id?: string;
  voximplant_caller_id?: string;
  telephony_provider?: string;
  asterisk_ari_url?: string;
  asterisk_ari_username?: string;
  asterisk_ari_password?: string;
  asterisk_stasis_app?: string;
  asterisk_sip_trunk?: string;
  asterisk_caller_id?: string;
  asterisk_context?: string;
  asterisk_endpoint_template?: string;
  telegram_bot_token?: string;
  telegram_default_chat_id?: string;
  telegram_session_string?: string;
  telegram_api_id?: string;
  telegram_api_hash?: string;
  whatsapp_provider?: string;
  whatsapp_instance_id?: string;
  whatsapp_api_token?: string;
  whatsapp_api_url?: string;
  smtp_host?: string;
  smtp_port?: number;
  smtp_user?: string;
  smtp_password?: string;
  smtp_from_email?: string;
  postcall_llm_api_key?: string;
  postcall_llm_base_url?: string;
  postcall_llm_model?: string;
  public_webhook_base_url?: string;
}

export interface PublicCredentialsResponse {
  elevenlabs_voice_id?: string;
  elevenlabs_llm_model?: string;
  elevenlabs_tts_model?: string;
  elevenlabs_tts_speed?: number;
  elevenlabs_tts_stability?: number;
  elevenlabs_bg_sound?: string;
  elevenlabs_bg_volume?: number;
  elevenlabs_filter_preset?: string;
  elevenlabs_room_reverb?: string;
  voximplant_account_id?: string | number;
  voximplant_application_id?: string | number;
  voximplant_rule_id?: string | number;
  voximplant_caller_id?: string;
  telephony_provider?: string;
  asterisk_ari_url?: string;
  asterisk_ari_username?: string;
  asterisk_stasis_app?: string;
  asterisk_sip_trunk?: string;
  asterisk_caller_id?: string;
  asterisk_context?: string;
  asterisk_endpoint_template?: string;
  asterisk_configured?: boolean;
  asterisk_ari_password_configured?: boolean;
  postcall_llm_base_url?: string;
  postcall_llm_model?: string;
  public_webhook_base_url?: string;
  whatsapp_provider?: string;
  whatsapp_instance_id?: string;
  whatsapp_api_url?: string;
  smtp_host?: string;
  smtp_port?: number;
  smtp_user?: string;
  smtp_from_email?: string;
  telegram_default_chat_id?: string;
  secret_masks?: Record<string, string>;
}

export interface ElevenLabsVoiceOption {
  voice_id: string;
  name: string;
  category?: string;
  labels?: Record<string, string>;
  preview_url?: string;
}

export interface ElevenLabsQuotaInfo {
  tier?: string;
  character_count?: number;
  character_limit?: number;
  remaining_credits?: number;
  remaining_characters?: number;
  can_extend?: boolean;
  exhausted?: boolean;
  status?: string;
}

export interface WorkspaceResponse {
  ok?: boolean;
  initialized: boolean;
  db: DB | null;
  meta?: Record<string, unknown>;
}

export interface HttpToolTestRequest {
  method: string;
  url: string;
  mode?: string;
  query?: string;
  headers?: Record<string, string> | string | null;
  body?: string | Record<string, unknown> | null;
  parameters?: Record<string, unknown> | null;
  timeout_ms?: number;
  idempotency_key?: string;
  replacement?: string;
  mock_response?: string;
  mock_code?: number;
}

export interface HttpToolTestResponse {
  ok: boolean;
  simulated?: boolean;
  status: number;
  latency_ms: number;
  conflict: boolean;
  operation_id: string | null;
  options: string[];
  response_text: string;
  response_json: unknown;
}

export interface WebRtcSessionRequest {
  campaign_id?: string;
  supplier_name?: string;
  phone?: string;
  lead_source?: string;
  auto_sync?: boolean;
  fresh_call?: boolean;
}

export interface WebRtcSessionResponse {
  attempt_id: string;
  campaign_id: string;
  mode: "live" | "dry_run";
  elevenlabs_agent_id: string | null;
  signed_url: string | null;
  conversation_token: string | null;
  dynamic_variables: Record<string, string>;
  registered_client_tools: string[];
  message: string;
}

export interface BackendTranscriptTurn {
  role: "agent" | "user" | "system";
  text: string;
  timestamp_sec: number;
}

export interface BackendToolExecuteResponse {
  tool_call_id: string;
  tool_name: string;
  ok: boolean;
  http_status: number;
  conflict: boolean;
  idempotency_key: string | null;
  deduplicated: boolean;
  latency_ms: number;
  result: unknown;
  agent_text: string;
}

export interface BackendCallRecord {
  attempt_id: string;
  campaign_id: string;
  phone: string;
  created_at: string;
  completed_at?: string | null;
  elevenlabs_conversation_id?: string | null;
  recording_url?: string | null;
  axes?: Record<string, unknown>;
  extracted_fields?: Record<string, unknown>;
  items?: Array<Record<string, unknown>>;
  provenance?: Record<string, unknown>;
  transcript?: BackendTranscriptTurn[];
  tool_calls?: BackendToolExecuteResponse[];
  [key: string]: unknown;
}

export interface SyncAgentResponse {
  synced?: boolean;
  mode?: string;
  elevenlabs_agent_id?: string | null;
  compiled_system_prompt?: string;
  registered_tools?: string[];
  message?: string;
  [key: string]: unknown;
}

export interface TelephonyConnectResponse {
  connected?: boolean;
  mode?: string;
  provider?: string;
  message?: string;
  error?: string;
  account_id?: string;
  [key: string]: unknown;
}

export interface AsteriskEndpoint {
  technology: string;
  resource: string;
  state: string | null;
  channel_ids: string[];
  endpoint: string;
}

export interface AsteriskEndpointsResponse {
  provider: string;
  configured: boolean;
  endpoints: AsteriskEndpoint[];
  message?: string;
  error?: string;
}

export interface AsteriskDialResponse {
  ok?: boolean;
  mode?: string;
  provider?: string;
  attempt_id?: string;
  campaign_id?: string;
  channel_id?: string;
  endpoint?: string;
  to?: string;
  caller_id?: string;
  message?: string;
  error?: string;
  blocked_by_stop_list?: boolean;
  [key: string]: unknown;
}

export interface TelephonyHangupResponse {
  ok: boolean;
  hung_up?: boolean;
  provider?: string;
  attempt_id?: string;
  call_id?: string;
  channel_id?: string;
  tech_status?: string;
  reason?: string;
  error?: string;
  [key: string]: unknown;
}

export interface CallerIdsResponse {
  provider: string;
  configured: boolean;
  default_caller_id: string;
  caller_ids: string[];
  endpoints?: AsteriskEndpoint[];
}

export interface VoximplantDialResponse {
  ok?: boolean;
  mode?: string;
  provider?: string;
  attempt_id?: string;
  campaign_id?: string;
  to?: string;
  caller_id?: string;
  message?: string;
  error?: string;
  blocked_by_stop_list?: boolean;
  refusal_id?: string;
  refusal_category?: string;
  script_custom_data?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface VoximplantHangupResponse {
  ok: boolean;
  attempt_id?: string;
  tech_status?: string;
  reason?: string;
  error?: string;
  [key: string]: unknown;
}

export interface DialerCampaignStatus {
  campaign_id?: string;
  campaign_name?: string;
  enabled?: boolean;
  concurrency?: number;
  [key: string]: unknown;
}

export interface CsvImportResponse {
  imported: unknown[];
  duplicates_skipped: number;
  invalid_skipped: number;
  [key: string]: unknown;
}

export interface RefusalRecord {
  id: string;
  attempt_id?: string;
  campaign_id?: string;
  review_status?: string;
  manager_note?: string | null;
  [key: string]: unknown;
}

export interface MessengerProfilePublic {
  id: string;
  name: string;
  agent_id?: string | null;
  telegram_configured: boolean;
  telegram_mode: string;
  telegram_default_chat_id?: string | null;
  whatsapp_configured: boolean;
  whatsapp_provider: string;
  whatsapp_instance_id?: string | null;
  whatsapp_api_url?: string | null;
  email_configured: boolean;
  smtp_host?: string | null;
  smtp_port: number;
  smtp_user?: string | null;
  smtp_from_email?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface MessengerProfileUpsertPayload {
  id?: string;
  name: string;
  agent_id?: string | null;
  telegram_session_string?: string;
  telegram_api_id?: string;
  telegram_api_hash?: string;
  telegram_bot_token?: string;
  whatsapp_provider?: string;
  whatsapp_instance_id?: string;
  whatsapp_api_token?: string;
  whatsapp_api_url?: string;
  smtp_host?: string;
  smtp_port?: number;
  smtp_user?: string;
  smtp_password?: string;
  smtp_from_email?: string;
}

export interface MessagingStatusResponse {
  telegram: {
    configured: boolean;
    mode?: string;
    default_chat_id?: string | null;
    gateway_url?: string | null;
  };
  whatsapp: {
    configured: boolean;
    provider?: string;
    instance_id?: string | null;
    api_url?: string | null;
  };
  email: {
    configured: boolean;
    smtp_host?: string | null;
    smtp_port?: number;
    smtp_user?: string | null;
    smtp_from_email?: string | null;
  };
  stats?: {
    total?: number;
    sent?: number;
    queued?: number;
    failed?: number;
  };
  [key: string]: unknown;
}

export interface FollowupMessageRecord {
  id: string;
  attempt_id?: string | null;
  campaign_id?: string;
  channel: string;
  raw_recipient?: string;
  normalized_recipient?: string;
  subject?: string | null;
  message: string;
  status: string;
  provider?: string;
  provider_message_id?: string | null;
  error?: string | null;
  created_at?: string;
  sent_at?: string | null;
  [key: string]: unknown;
}

function extractErrorDetail(parsed: unknown, status: number): string {
  let detail = `HTTP ${status}`;
  if (parsed && typeof parsed === "object") {
    const obj = parsed as Record<string, unknown>;
    if (typeof obj.detail === "string") {
      detail = obj.detail;
    } else if (typeof obj.error === "string") {
      detail = obj.error;
    } else if (typeof obj.message === "string") {
      detail = obj.message;
    } else {
      detail = JSON.stringify(obj);
    }
  } else if (typeof parsed === "string" && parsed.trim().length > 0) {
    detail = parsed;
  }
  return detail;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const isForm =
    typeof FormData !== "undefined" && init?.body instanceof FormData;
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...((init?.headers as Record<string, string> | undefined) ?? {}),
  };
  if (init?.body && !isForm && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, {
    ...init,
    headers,
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      extractErrorDetail(parsed, response.status),
    );
  }

  return parsed as T;
}

async function requestBlob(url: string, init?: RequestInit): Promise<Blob> {
  const headers: Record<string, string> = {
    Accept: "audio/mpeg, audio/*, application/json",
    ...((init?.headers as Record<string, string> | undefined) ?? {}),
  };
  if (init?.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, {
    ...init,
    headers,
  });

  if (!response.ok) {
    const text = await response.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = text;
      }
    }
    throw new ApiError(
      response.status,
      extractErrorDetail(parsed, response.status),
    );
  }

  return response.blob();
}

export interface MobileStatus {
  state: "unconfigured" | "offline" | "connecting" | "ready" | "busy" | "error";
  enabled: boolean;
  ready: boolean;
  device: string;
  message: string;
}

export const backendApi = {
  mobile(action: "status" | "connect" | "disconnect" = "status") {
    return requestJson<MobileStatus>("/api/telephony/mobile/" + action, {
      method: action === "status" ? "GET" : "POST",
      headers: { "X-Mobile-Control": "1" },
      cache: "no-store",
    });
  },
  cancelCallback(campaignId: string, phone: string) {
    return requestJson<{ ok: boolean; cancelled: boolean }>("/api/contacts/cancel-callback", {
      method: "POST",
      body: JSON.stringify({ campaign_id: campaignId, phone }),
    });
  },
  getHealth(): Promise<HealthStatus> {
    return requestJson<HealthStatus>("/api/health");
  },

  getPublicCredentials(): Promise<PublicCredentialsResponse> {
    return requestJson<PublicCredentialsResponse>("/api/system/credentials");
  },

  saveCredentials(payload: CredentialsPayload): Promise<HealthStatus> {
    return requestJson<HealthStatus>("/api/settings/credentials", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listVoices(): Promise<{ voices: ElevenLabsVoiceOption[] }> {
    return requestJson<{ voices: ElevenLabsVoiceOption[] }>("/api/voices");
  },

  getElevenLabsQuota(): Promise<{
    configured: boolean;
    quota: ElevenLabsQuotaInfo | null;
  }> {
    return requestJson<{
      configured: boolean;
      quota: ElevenLabsQuotaInfo | null;
    }>("/api/elevenlabs/quota");
  },

  getWorkspace(): Promise<WorkspaceResponse> {
    return requestJson<WorkspaceResponse>("/api/workspace");
  },

  hydrateWorkspace(db: DB): Promise<WorkspaceResponse> {
    return requestJson<WorkspaceResponse>("/api/workspace/hydrate", {
      method: "POST",
      body: JSON.stringify({ db }),
    });
  },

  saveWorkspace(db: DB, syncElevenlabs = false): Promise<WorkspaceResponse> {
    return requestJson<WorkspaceResponse>("/api/workspace", {
      method: "PUT",
      body: JSON.stringify({ db, sync_elevenlabs: syncElevenlabs }),
    });
  },

  syncCampaignAgent(campaignId: string): Promise<SyncAgentResponse> {
    return requestJson<SyncAgentResponse>(
      `/api/campaigns/${encodeURIComponent(campaignId)}/sync-agent`,
      { method: "POST" },
    );
  },

  createWebRtcSession(
    payload: WebRtcSessionRequest,
  ): Promise<WebRtcSessionResponse> {
    return requestJson<WebRtcSessionResponse>("/api/webrtc/session", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  executeTool(payload: {
    attempt_id?: string | null;
    campaign_id: string;
    tool_name: string;
    parameters: Record<string, unknown>;
    idempotency_key?: string;
  }): Promise<BackendToolExecuteResponse> {
    return requestJson<BackendToolExecuteResponse>("/api/tools/execute", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  completeCall(
    attemptId: string,
    payload: {
      elevenlabs_conversation_id?: string | null;
      tech_status?: string;
      transcript?: BackendTranscriptTurn[];
      recording_url?: string | null;
    },
  ): Promise<BackendCallRecord> {
    return requestJson<BackendCallRecord>(
      `/api/calls/${encodeURIComponent(attemptId)}/complete`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  },

  simulateCall(scenario: string, campaignId: string): Promise<BackendCallRecord> {
    return requestJson<BackendCallRecord>("/api/calls/simulate", {
      method: "POST",
      body: JSON.stringify({ scenario, campaign_id: campaignId }),
    });
  },

  testHttpTool(payload: HttpToolTestRequest): Promise<HttpToolTestResponse> {
    return requestJson<HttpToolTestResponse>("/api/tools/test-http", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  previewTtsAudio(payload: {
    text: string;
    voice_id?: string;
    speed?: number;
    stability?: number;
  }): Promise<Blob> {
    return requestBlob("/api/tts/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  connectTelephony(
    provider?: "voximplant_ru" | "asterisk",
  ): Promise<TelephonyConnectResponse> {
    const qs = provider ? `?provider=${encodeURIComponent(provider)}` : "";
    return requestJson<TelephonyConnectResponse>(
      `/api/telephony/connect${qs}`,
      {
        method: "POST",
      },
    );
  },

  listCallerIds(
    provider?: "voximplant_ru" | "asterisk",
  ): Promise<CallerIdsResponse> {
    const qs = provider ? `?provider=${encodeURIComponent(provider)}` : "";
    return requestJson<CallerIdsResponse>(`/api/telephony/caller-ids${qs}`);
  },

  listAsteriskEndpoints(): Promise<AsteriskEndpointsResponse> {
    return requestJson<AsteriskEndpointsResponse>(
      "/api/telephony/asterisk/endpoints",
    );
  },

  dialAsterisk(payload: {
    campaign_id?: string;
    to: string;
    caller_id?: string;
    supplier_name?: string;
    endpoint_override?: string;
    attempt_id?: string;
  }): Promise<AsteriskDialResponse> {
    return requestJson<AsteriskDialResponse>("/api/telephony/asterisk/dial", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  hangupAsterisk(payload: {
    attempt_id?: string;
    call_id?: string;
    channel_id?: string;
    reason?: string;
  }): Promise<TelephonyHangupResponse> {
    return requestJson<TelephonyHangupResponse>(
      "/api/telephony/asterisk/hangup",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  },

  dialTelephony(payload: {
    campaign_id?: string;
    to: string;
    caller_id?: string;
    supplier_name?: string;
    endpoint_override?: string;
    attempt_id?: string;
    provider?: "voximplant_ru" | "asterisk";
  }): Promise<VoximplantDialResponse> {
    return requestJson<VoximplantDialResponse>("/api/telephony/dial", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  hangupTelephony(payload: {
    attempt_id?: string;
    call_id?: string;
    channel_id?: string;
    reason?: string;
    provider?: "voximplant_ru" | "asterisk";
  }): Promise<TelephonyHangupResponse> {
    return requestJson<TelephonyHangupResponse>("/api/telephony/hangup", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  dialVoximplant(payload: {
    campaign_id: string;
    to: string;
    caller_id?: string;
    supplier_name?: string;
    lead_source?: string;
    attempt_id?: string;
  }): Promise<VoximplantDialResponse> {
    return requestJson<VoximplantDialResponse>(
      "/api/telephony/voximplant/dial",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  },

  hangupVoximplant(payload: {
    attempt_id: string;
  }): Promise<VoximplantHangupResponse> {
    return requestJson<VoximplantHangupResponse>(
      "/api/telephony/voximplant/hangup",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  },

  getDialerStatus(): Promise<{ campaigns: DialerCampaignStatus[] }> {
    return requestJson<{ campaigns: DialerCampaignStatus[] }>(
      "/api/dialer/status",
    );
  },

  startDialer(
    campaignId: string,
    concurrency?: number,
    mobile = false,
  ): Promise<DialerCampaignStatus> {
    return requestJson<DialerCampaignStatus>(
      `/api/dialer/${encodeURIComponent(campaignId)}/start`,
      {
        method: "POST",
        headers: mobile ? { "X-Mobile-Control": "1" } : undefined,
        body: JSON.stringify(concurrency ? { concurrency } : {}),
      },
    );
  },

  pauseDialer(campaignId: string): Promise<DialerCampaignStatus> {
    return requestJson<DialerCampaignStatus>(
      `/api/dialer/${encodeURIComponent(campaignId)}/pause`,
      { method: "POST" },
    );
  },

  tickDialer(
    campaignId: string,
    options?: { max_calls?: number; force_ignore_window?: boolean },
  ): Promise<Record<string, unknown>> {
    return requestJson<Record<string, unknown>>(
      `/api/dialer/${encodeURIComponent(campaignId)}/tick`,
      {
        method: "POST",
        body: JSON.stringify(options ?? {}),
      },
    );
  },

  importContactsCsv(
    csvText: string,
    campaignId = "agro-procurement-default",
  ): Promise<CsvImportResponse> {
    return requestJson<CsvImportResponse>("/api/contacts/import-csv", {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText, campaign_id: campaignId }),
    });
  },

  uploadKbDocument(
    campaignId: string,
    file: File,
    title?: string,
  ): Promise<unknown> {
    const form = new FormData();
    form.append("file", file);
    if (title !== undefined) {
      form.append("title", title);
    }
    return requestJson<unknown>(
      `/api/campaigns/${encodeURIComponent(campaignId)}/kb/upload`,
      {
        method: "POST",
        body: form,
      },
    );
  },

  reviewRefusal(
    refusalId: string,
    reviewStatus: "pending" | "confirmed_stop" | "returned_to_queue",
    managerNote?: string,
  ): Promise<RefusalRecord> {
    return requestJson<RefusalRecord>(
      `/api/refusals/${encodeURIComponent(refusalId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({
          review_status: reviewStatus,
          manager_note: managerNote,
        }),
      },
    );
  },

  getMessagingStatus(): Promise<MessagingStatusResponse> {
    return requestJson<MessagingStatusResponse>("/api/messaging/status");
  },

  listMessagingProfiles(): Promise<MessengerProfilePublic[]> {
    return requestJson<MessengerProfilePublic[]>("/api/messaging/profiles");
  },

  createMessagingProfile(
    payload: MessengerProfileUpsertPayload,
  ): Promise<MessengerProfilePublic> {
    return requestJson<MessengerProfilePublic>("/api/messaging/profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  deleteMessagingProfile(profileId: string): Promise<{ ok: boolean }> {
    return requestJson<{ ok: boolean }>(
      `/api/messaging/profiles/${encodeURIComponent(profileId)}`,
      { method: "DELETE" },
    );
  },

  listFollowupMessages(
    campaignId?: string,
  ): Promise<FollowupMessageRecord[]> {
    const qs = campaignId
      ? `?campaign_id=${encodeURIComponent(campaignId)}`
      : "";
    return requestJson<FollowupMessageRecord[]>(
      `/api/messaging/messages${qs}`,
    );
  },

  retryFollowupMessage(messageId: string): Promise<FollowupMessageRecord> {
    return requestJson<FollowupMessageRecord>(
      `/api/messaging/retry/${encodeURIComponent(messageId)}`,
      { method: "POST" },
    );
  },

  exportOffersCsvUrl(campaignId?: string): string {
    const qs = campaignId
      ? `?campaign_id=${encodeURIComponent(campaignId)}`
      : "";
    return `/api/export/offers.csv${qs}`;
  },

  exportOffersJsonUrl(campaignId?: string): string {
    const qs = campaignId
      ? `?campaign_id=${encodeURIComponent(campaignId)}`
      : "";
    return `/api/export/offers.json${qs}`;
  },

  exportRefusalsCsvUrl(campaignId?: string): string {
    const qs = campaignId
      ? `?campaign_id=${encodeURIComponent(campaignId)}`
      : "";
    return `/api/export/refusals.csv${qs}`;
  },
};
