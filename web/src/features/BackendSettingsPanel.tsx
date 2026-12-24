import { useEffect, useRef, useState } from "react";
import { Info, Panel, Switch, B } from "@/components/shared/common";
import { Field, Secondary, StatusBadge } from "@/features/fields";
import { useDB } from "@/stores/useDB";
import {
  backendApi,
  type AsteriskDialResponse,
  type AsteriskEndpointsResponse,
  type CallerIdsResponse,
  type CredentialsPayload,
  type ElevenLabsQuotaInfo,
  type ElevenLabsVoiceOption,
  type HealthStatus,
  type MessengerProfilePublic,
} from "@/services/backendApi";
import { toast } from "sonner";

const BG_SOUND_OPTIONS = [
  { id: "office1", name: "office1 · тихий офис" },
  { id: "office2", name: "office2 · живой отдел закупок (шумнее)" },
  { id: "city", name: "city · улица / дорога" },
  { id: "typing", name: "typing · офис и клавиатура" },
  { id: "none", name: "none · без фонового шума" },
];

const FILTER_PRESETS = [
  { id: "bright_phone", name: "bright_phone · HD-гарнитура" },
  { id: "phone", name: "phone · обычная телефонная линия" },
  { id: "low_quality_phone", name: "low_quality_phone · глухая сотовая связь (макс. телефон)" },
  { id: "cheap_microphone", name: "cheap_microphone · бытовой микрофон" },
  { id: "old_radio", name: "old_radio · узкая полоса lo-fi" },
  { id: "none", name: "none · чистый микрофон" },
];

export function BackendSettingsPanel({
  close,
  onSaved,
  initialTab = 0,
}: {
  close: () => void;
  onSaved?: (health: HealthStatus) => void;
  initialTab?: number;
}) {
  const [tab, setTab] = useState(initialTab);
  const agents = useDB((s) => s.d.agents);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [voices, setVoices] = useState<ElevenLabsVoiceOption[]>([]);
  const [quota, setQuota] = useState<ElevenLabsQuotaInfo | null>(null);
  const [callerInfo, setCallerInfo] = useState<CallerIdsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [telephonyBusy, setTelephonyBusy] = useState(false);
  const [callerBusy, setCallerBusy] = useState(false);
  const [telephonyNote, setTelephonyNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const [elevenlabsApiKey, setElevenlabsApiKey] = useState("");
  const [voiceId, setVoiceId] = useState("");
  const [llmModel, setLlmModel] = useState("gemini-2.0-flash");
  const [ttsSpeed, setTtsSpeed] = useState("1.03");
  const [bgSound, setBgSound] = useState("office1");
  const [bgVolume, setBgVolume] = useState("0.09");
  const [filterPreset, setFilterPreset] = useState("bright_phone");

  const [voxAccountId, setVoxAccountId] = useState("");
  const [voxApiKey, setVoxApiKey] = useState("");
  const [voxApplicationId, setVoxApplicationId] = useState("");
  const [voxRuleId, setVoxRuleId] = useState("");
  const [voxCallerId, setVoxCallerId] = useState("");
  const [publicWebhookBaseUrl, setPublicWebhookBaseUrl] = useState("");
  const [telephonyProvider, setTelephonyProvider] = useState<
    "voximplant_ru" | "asterisk"
  >("voximplant_ru");
  const [asteriskAriUrl, setAsteriskAriUrl] = useState("");
  const [asteriskAriUsername, setAsteriskAriUsername] = useState("");
  const [asteriskAriPassword, setAsteriskAriPassword] = useState("");
  const [asteriskStasisApp, setAsteriskStasisApp] = useState("");
  const [asteriskSipTrunk, setAsteriskSipTrunk] = useState("");
  const [asteriskCallerId, setAsteriskCallerId] = useState("");
  const [asteriskContext, setAsteriskContext] = useState("");
  const [asteriskEndpointTemplate, setAsteriskEndpointTemplate] = useState("");
  const [asteriskEndpoints, setAsteriskEndpoints] =
    useState<AsteriskEndpointsResponse | null>(null);
  const [asteriskTo, setAsteriskTo] = useState("");
  const [asteriskEndpointOverride, setAsteriskEndpointOverride] = useState("");
  const [asteriskDialBusy, setAsteriskDialBusy] = useState(false);
  const [asteriskHangupBusy, setAsteriskHangupBusy] = useState(false);
  const [asteriskDialResult, setAsteriskDialResult] =
    useState<AsteriskDialResponse | null>(null);
  const [asteriskHangupNote, setAsteriskHangupNote] = useState("");

  const [telegramSessionString, setTelegramSessionString] = useState("");
  const [telegramBotToken, setTelegramBotToken] = useState("");
  const [telegramDefaultChatId, setTelegramDefaultChatId] = useState("");
  const [whatsappInstanceId, setWhatsappInstanceId] = useState("");
  const [whatsappApiToken, setWhatsappApiToken] = useState("");
  const [whatsappApiUrl, setWhatsappApiUrl] = useState("");
  const [smtpHost, setSmtpHost] = useState("");
  const [smtpUser, setSmtpUser] = useState("");
  const [smtpFromEmail, setSmtpFromEmail] = useState("");
  const [smtpPassword, setSmtpPassword] = useState("");
  const [postcallLlmBaseUrl, setPostcallLlmBaseUrl] = useState("");
  const [postcallLlmModel, setPostcallLlmModel] = useState("");
  const [postcallLlmApiKey, setPostcallLlmApiKey] = useState("");
  const [secretMasks, setSecretMasks] = useState<Record<string, string>>({});

  const [msgProfiles, setMsgProfiles] = useState<MessengerProfilePublic[]>([]);
  const [newProfName, setNewProfName] = useState("");
  const [newProfAgent, setNewProfAgent] = useState("");
  const [newProfTgSession, setNewProfTgSession] = useState("");
  const [newProfWaInstance, setNewProfWaInstance] = useState("");
  const [newProfWaToken, setNewProfWaToken] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);

    backendApi
      .getHealth()
      .then((result) => {
        if (cancelled) return;
        setHealth(result);
        setVoiceId(result.elevenlabs_voice_id || "");
        setLlmModel(result.elevenlabs_llm_model || "gemini-2.0-flash");
        setTtsSpeed(String(result.elevenlabs_tts_speed ?? 1.03));
        setBgSound(result.elevenlabs_bg_sound || "office1");
        setBgVolume(String(result.elevenlabs_bg_volume ?? 0.09));
        setFilterPreset(result.elevenlabs_filter_preset || "bright_phone");
        if (result.telephony_provider === "asterisk")
          setTelephonyProvider("asterisk");
        else if (result.telephony_provider === "voximplant_ru")
          setTelephonyProvider("voximplant_ru");
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : "Не удалось загрузить статус сервера",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    backendApi
      .getPublicCredentials()
      .then((creds) => {
        if (cancelled) return;
        setSecretMasks(creds.secret_masks ?? {});
        if (creds.elevenlabs_voice_id) setVoiceId(creds.elevenlabs_voice_id);
        if (creds.elevenlabs_llm_model) setLlmModel(creds.elevenlabs_llm_model);
        if (creds.elevenlabs_tts_speed !== undefined)
          setTtsSpeed(String(creds.elevenlabs_tts_speed));
        if (creds.elevenlabs_bg_sound) setBgSound(creds.elevenlabs_bg_sound);
        if (creds.elevenlabs_bg_volume !== undefined)
          setBgVolume(String(creds.elevenlabs_bg_volume));
        if (creds.elevenlabs_filter_preset)
          setFilterPreset(creds.elevenlabs_filter_preset);
        if (creds.voximplant_account_id !== undefined)
          setVoxAccountId(String(creds.voximplant_account_id));
        if (creds.voximplant_application_id !== undefined)
          setVoxApplicationId(String(creds.voximplant_application_id));
        if (creds.voximplant_rule_id !== undefined)
          setVoxRuleId(String(creds.voximplant_rule_id));
        if (creds.voximplant_caller_id)
          setVoxCallerId(creds.voximplant_caller_id);
        if (creds.telephony_provider === "asterisk")
          setTelephonyProvider("asterisk");
        else if (creds.telephony_provider === "voximplant_ru")
          setTelephonyProvider("voximplant_ru");
        if (typeof creds.asterisk_ari_url === "string")
          setAsteriskAriUrl(creds.asterisk_ari_url);
        if (typeof creds.asterisk_ari_username === "string")
          setAsteriskAriUsername(creds.asterisk_ari_username);
        if (typeof creds.asterisk_stasis_app === "string")
          setAsteriskStasisApp(creds.asterisk_stasis_app);
        if (typeof creds.asterisk_sip_trunk === "string")
          setAsteriskSipTrunk(creds.asterisk_sip_trunk);
        if (typeof creds.asterisk_caller_id === "string")
          setAsteriskCallerId(creds.asterisk_caller_id);
        if (typeof creds.asterisk_context === "string")
          setAsteriskContext(creds.asterisk_context);
        if (typeof creds.asterisk_endpoint_template === "string")
          setAsteriskEndpointTemplate(creds.asterisk_endpoint_template);
        if (creds.public_webhook_base_url)
          setPublicWebhookBaseUrl(creds.public_webhook_base_url);
        if (creds.telegram_default_chat_id)
          setTelegramDefaultChatId(creds.telegram_default_chat_id);
        if (creds.whatsapp_instance_id)
          setWhatsappInstanceId(creds.whatsapp_instance_id);
        if (creds.whatsapp_api_url) setWhatsappApiUrl(creds.whatsapp_api_url);
        if (creds.smtp_host) setSmtpHost(creds.smtp_host);
        if (creds.smtp_user) setSmtpUser(creds.smtp_user);
        if (creds.smtp_from_email) setSmtpFromEmail(creds.smtp_from_email);
        if (creds.postcall_llm_base_url)
          setPostcallLlmBaseUrl(creds.postcall_llm_base_url);
        if (creds.postcall_llm_model)
          setPostcallLlmModel(creds.postcall_llm_model);
      })
      .catch(() => {});

    backendApi
      .listVoices()
      .then((result) => {
        if (!cancelled) setVoices(result.voices ?? []);
      })
      .catch(() => {});

    backendApi
      .getElevenLabsQuota()
      .then((result) => {
        if (!cancelled) setQuota(result.quota ?? null);
      })
      .catch(() => {});

    backendApi
      .listCallerIds()
      .then((result) => {
        if (!cancelled) setCallerInfo(result);
      })
      .catch(() => {});

    backendApi
      .listMessagingProfiles()
      .then((list) => {
        if (!cancelled) setMsgProfiles(list ?? []);
      })
      .catch(() => {});

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!previewUrl) return;
    const audio = audioRef.current;
    if (!audio) return;
    try {
      const played = audio.play();
      if (played && typeof played.catch === "function") {
        void played.catch(() => {});
      }
    } catch {
      // Browser may block autoplay; the user can start playback with controls.
    }
  }, [previewUrl]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const voiceOptions = [
    ...voices.map((voice) => ({
      id: voice.voice_id,
      name: `${voice.name}${voice.category ? " · " + voice.category : ""}`,
    })),
    ...(voiceId && !voices.some((voice) => voice.voice_id === voiceId)
      ? [{ id: voiceId, name: `${voiceId} · текущий` }]
      : []),
  ];

  const handlePreviewVoice = async () => {
    setPreviewing(true);
    setError(null);
    try {
      const blob = await backendApi.previewTtsAudio({
        text: "Алло, добрый день. Это Александр, компания ЮгАгро, удобно сейчас говорить?",
      });
      const url = URL.createObjectURL(blob);
      setPreviewUrl(url);
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "Не удалось получить аудио ElevenLabs";
      setError(message);
      toast.error(message);
    } finally {
      setPreviewing(false);
    }
  };

  const handleConnectTelephony = async () => {
    setTelephonyBusy(true);
    setError(null);
    try {
      const result = await backendApi.connectTelephony(telephonyProvider);
      const connected = Boolean(result.connected);
      const message =
        typeof result.message === "string" && result.message.trim()
          ? result.message
          : connected
            ? "Соединение с АТС установлено"
            : "Соединение с АТС не установлено";
      setTelephonyNote(message);
      if (connected) {
        toast.success(message);
      } else {
        toast.error(message);
      }
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "Не удалось проверить соединение АТС";
      setError(message);
      toast.error(message);
    } finally {
      setTelephonyBusy(false);
    }
  };

  const handleLoadCallerIds = async () => {
    setCallerBusy(true);
    setError(null);
    try {
      const provider = telephonyProvider;
      const result = await backendApi.listCallerIds(provider);
      setCallerInfo(result);
      if (provider === "asterisk") {
        if (!asteriskCallerId && result.default_caller_id) {
          setAsteriskCallerId(result.default_caller_id);
        }
        const endpointResult = await backendApi
          .listAsteriskEndpoints()
          .catch((err): AsteriskEndpointsResponse => ({
            provider: "asterisk",
            configured: false,
            endpoints: [],
            error:
              err instanceof Error
                ? err.message
                : "Не удалось загрузить телефоны Asterisk",
          }));
        setAsteriskEndpoints(endpointResult);
        toast.success(
          `Загружено номеров/телефонов Asterisk: ${result.caller_ids?.length ?? 0}, эндпоинтов: ${endpointResult.endpoints?.length ?? 0}`,
        );
      } else {
        setAsteriskEndpoints(null);
        if (!voxCallerId && result.default_caller_id) {
          setVoxCallerId(result.default_caller_id);
        }
        toast.success(
          `Загружено номеров АТС: ${result.caller_ids?.length ?? 0}`,
        );
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Не удалось загрузить номера АТС";
      setError(message);
      toast.error(message);
    } finally {
      setCallerBusy(false);
    }
  };

  const handleAsteriskDial = async () => {
    const to = asteriskTo.trim();
    if (!to) {
      toast.error("Укажите номер или SIP-расширение");
      return;
    }
    setAsteriskDialBusy(true);
    setError(null);
    setAsteriskHangupNote("");
    try {
      const result = await backendApi.dialAsterisk({
        to,
        endpoint_override: asteriskEndpointOverride.trim() || undefined,
      });
      setAsteriskDialResult(result);
      const failed = result.ok === false || Boolean(result.error);
      const message =
        result.message ||
        (failed
          ? result.error || "Не удалось позвонить через Asterisk"
          : "Тестовый звонок через Asterisk запущен");
      if (failed) toast.error(message);
      else toast.success(message);
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "Не удалось позвонить через Asterisk";
      setError(message);
      toast.error(message);
    } finally {
      setAsteriskDialBusy(false);
    }
  };

  const handleAsteriskHangup = async () => {
    if (!asteriskDialResult?.attempt_id && !asteriskDialResult?.channel_id) return;
    setAsteriskHangupBusy(true);
    setError(null);
    try {
      const result = await backendApi.hangupAsterisk({
        attempt_id: asteriskDialResult.attempt_id,
        call_id: asteriskDialResult.attempt_id,
        channel_id: asteriskDialResult.channel_id,
      });
      if (result.ok) {
        setAsteriskHangupNote(
          result.tech_status
            ? `Тестовый звонок завершён (${result.tech_status})`
            : "Тестовый звонок завершён",
        );
        toast.success("Тестовый звонок через Asterisk завершён");
      } else {
        const message = result.error || "Не удалось завершить звонок";
        setError(message);
        toast.error(message);
      }
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "Не удалось завершить звонок Asterisk";
      setError(message);
      toast.error(message);
    } finally {
      setAsteriskHangupBusy(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const payload: CredentialsPayload = {};

      if (elevenlabsApiKey.trim()) {
        payload.elevenlabs_api_key = elevenlabsApiKey.trim();
      }
      if (voiceId.trim()) {
        payload.elevenlabs_voice_id = voiceId.trim();
      }
      if (llmModel.trim()) {
        payload.elevenlabs_llm_model = llmModel.trim();
      }
      const speedNumber = Number(ttsSpeed.replace(",", "."));
      if (ttsSpeed.trim() && Number.isFinite(speedNumber)) {
        payload.elevenlabs_tts_speed = Math.min(
          1.2,
          Math.max(0.7, speedNumber),
        );
      }
      if (bgSound) {
        payload.elevenlabs_bg_sound = bgSound;
      }
      const bgVolumeNumber = Number(bgVolume.replace(",", "."));
      if (bgVolume.trim() && Number.isFinite(bgVolumeNumber)) {
        payload.elevenlabs_bg_volume = Math.min(
          0.4,
          Math.max(0.01, bgVolumeNumber),
        );
      }
      if (filterPreset) {
        payload.elevenlabs_filter_preset = filterPreset;
      }

      if (voxAccountId.trim()) {
        payload.voximplant_account_id = voxAccountId.trim();
      }
      if (voxApiKey.trim()) {
        payload.voximplant_api_key = voxApiKey.trim();
      }
      if (voxApplicationId.trim()) {
        payload.voximplant_application_id = voxApplicationId.trim();
      }
      if (voxRuleId.trim()) {
        payload.voximplant_rule_id = voxRuleId.trim();
      }
      if (voxCallerId.trim()) {
        payload.voximplant_caller_id = voxCallerId.trim();
      }
      payload.telephony_provider = telephonyProvider;
      if (asteriskAriUrl.trim()) {
        payload.asterisk_ari_url = asteriskAriUrl.trim();
      }
      if (asteriskAriUsername.trim()) {
        payload.asterisk_ari_username = asteriskAriUsername.trim();
      }
      if (asteriskAriPassword.trim()) {
        payload.asterisk_ari_password = asteriskAriPassword.trim();
      }
      if (asteriskStasisApp.trim()) {
        payload.asterisk_stasis_app = asteriskStasisApp.trim();
      }
      if (asteriskSipTrunk.trim()) {
        payload.asterisk_sip_trunk = asteriskSipTrunk.trim();
      }
      if (asteriskCallerId.trim()) {
        payload.asterisk_caller_id = asteriskCallerId.trim();
      }
      if (asteriskContext.trim()) {
        payload.asterisk_context = asteriskContext.trim();
      }
      if (asteriskEndpointTemplate.trim()) {
        payload.asterisk_endpoint_template = asteriskEndpointTemplate.trim();
      }
      if (publicWebhookBaseUrl.trim()) {
        payload.public_webhook_base_url = publicWebhookBaseUrl.trim();
      }

      if (telegramSessionString.trim()) {
        payload.telegram_session_string = telegramSessionString.trim();
      }
      if (telegramBotToken.trim()) {
        payload.telegram_bot_token = telegramBotToken.trim();
      }
      if (telegramDefaultChatId.trim()) {
        payload.telegram_default_chat_id = telegramDefaultChatId.trim();
      }
      if (whatsappInstanceId.trim()) {
        payload.whatsapp_instance_id = whatsappInstanceId.trim();
      }
      if (whatsappApiToken.trim()) {
        payload.whatsapp_api_token = whatsappApiToken.trim();
      }
      if (whatsappApiUrl.trim()) {
        payload.whatsapp_api_url = whatsappApiUrl.trim();
      }
      if (smtpHost.trim()) {
        payload.smtp_host = smtpHost.trim();
      }
      if (smtpUser.trim()) {
        payload.smtp_user = smtpUser.trim();
      }
      if (smtpFromEmail.trim()) {
        payload.smtp_from_email = smtpFromEmail.trim();
      }
      if (smtpPassword.trim()) {
        payload.smtp_password = smtpPassword.trim();
      }
      if (postcallLlmBaseUrl.trim()) {
        payload.postcall_llm_base_url = postcallLlmBaseUrl.trim();
      }
      if (postcallLlmModel.trim()) {
        payload.postcall_llm_model = postcallLlmModel.trim();
      }
      if (postcallLlmApiKey.trim()) {
        payload.postcall_llm_api_key = postcallLlmApiKey.trim();
      }

      const updated = await backendApi.saveCredentials(payload);
      setHealth(updated);

      const freshCreds = await backendApi.getPublicCredentials().catch(() => null);
      if (freshCreds?.secret_masks) {
        setSecretMasks(freshCreds.secret_masks);
      }

      const ws = await backendApi.getWorkspace().catch(() => null);
      if (ws?.db) useDB.setState({ d: ws.db });

      onSaved?.(updated);
      toast.success("Настройки сохранены на сервере");

      setElevenlabsApiKey("");
      setVoxApiKey("");
      setAsteriskAriPassword("");
      setTelegramSessionString("");
      setTelegramBotToken("");
      setWhatsappApiToken("");
      setSmtpPassword("");
      setPostcallLlmApiKey("");
    } catch (err) {
      const message =
        err instanceof Error
          ? `Ошибка сохранения настроек: ${err.message}`
          : "Не удалось сохранить настройки";
      setError(message);
      toast.error(message);
    } finally {
      setSaving(false);
    }
  };

  const elevenConfigured = Boolean(health?.elevenlabs_configured);
  const voxConfigured = Boolean(health?.voximplant_configured);
  const asteriskConfigured = Boolean(health?.asterisk_configured);
  const activeTelephonyProvider = telephonyProvider;
  const tgConfigured = Boolean(health?.telegram_configured);
  const waConfigured = Boolean(health?.whatsapp_configured);
  const emailConfigured = Boolean(health?.email_configured);
  const activeChannels = [
    tgConfigured ? "Telegram" : "",
    waConfigured ? "WhatsApp" : "",
    emailConfigured ? "Email" : "",
  ].filter(Boolean);
  const quotaUsed = Number(quota?.character_count ?? 0);
  const quotaLimit = Number(quota?.character_limit ?? 0);
  const quotaRemaining = Number(
    quota?.remaining_credits ??
      quota?.remaining_characters ??
      Math.max(0, quotaLimit - quotaUsed),
  );
  const secretBadge = (key: string) => {
    const mask = secretMasks[key];
    return mask ? (
      <StatusBadge value="answered" label={`✓ Сохранён (${mask})`} />
    ) : (
      <StatusBadge value="Отключён" label="не задан" />
    );
  };
  const secretPlaceholder = (key: string) => {
    const mask = secretMasks[key];
    return mask
      ? `Сохранён на сервере: ${mask} (оставьте пустым, чтобы не менять)`
      : "Не задан — вставьте ключ и нажмите «Сохранить»";
  };

  return (
    <Panel side title="Сервер голосового AI и ОАТС" close={close}>
      <form
        className="stack"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
        }}
      >
        <div className="row">
          <StatusBadge
            value={elevenConfigured ? "answered" : "failed"}
            label={
              "ElevenLabs ConvAI · " +
              (elevenConfigured ? "подключён" : "не настроен")
            }
          />
          <StatusBadge
            value={
              quota
                ? quotaRemaining > 0 && !quota.exhausted
                  ? "answered"
                  : "failed"
                : "active"
            }
            label={
              "Квота символов · " +
              (quota
                ? `${quotaUsed.toLocaleString("ru-RU")} / ${quotaLimit.toLocaleString("ru-RU")} (осталось ${quotaRemaining.toLocaleString("ru-RU")})`
                : "нет данных")
            }
          />
          <StatusBadge
            value={
              activeTelephonyProvider === "voximplant_ru"
                ? voxConfigured
                  ? "answered"
                  : "active"
                : voxConfigured
                  ? "active"
                  : "Отключён"
            }
            label={
              "Voximplant RU SIP · " +
              (voxConfigured ? "готов" : "ожидает ключи") +
              (activeTelephonyProvider === "voximplant_ru" ? " · активен" : "")
            }
          />
          <StatusBadge
            value={
              activeTelephonyProvider === "asterisk"
                ? asteriskConfigured
                  ? "answered"
                  : "active"
                : asteriskConfigured
                  ? "active"
                  : "Отключён"
            }
            label={
              "Asterisk ARI · " +
              (asteriskConfigured ? "готов" : "ожидает настройки") +
              (activeTelephonyProvider === "asterisk" ? " · активен" : "")
            }
          />
          <StatusBadge
            value={activeChannels.length > 0 ? "answered" : "active"}
            label={
              "Telegram / WhatsApp / Email · " +
              (activeChannels.length > 0
                ? activeChannels.join(", ")
                : "не настроены")
            }
          />
        </div>

        {loading && <p role="status">Загрузка настроек сервера…</p>}
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}

        <Switch
          items={[
            "Голос и акустика",
            "Телефония (SIP / Asterisk)",
            "Мессенджеры и LLM",
          ]}
          value={tab}
          on={setTab}
        />

        {tab === 0 && (
          <div className="stack">
            <div className="v-fields">
              <Field
                label="ElevenLabs API Key (elevenlabs_api_key)"
                type="password"
                badge={secretBadge("elevenlabs_api_key")}
                placeholder={secretPlaceholder("elevenlabs_api_key")}
                value={elevenlabsApiKey}
                on={setElevenlabsApiKey}
              />
              <Field
                label="Голос ElevenLabs (elevenlabs_voice_id)"
                options={voiceOptions}
                value={voiceId}
                on={setVoiceId}
              />
              <Field
                label="Voice ID вручную (elevenlabs_voice_id)"
                value={voiceId}
                on={setVoiceId}
              />
              <Field
                label="Модель LLM агента (elevenlabs_llm_model)"
                value={llmModel}
                on={setLlmModel}
              />
              <Field
                label="Скорость речи (elevenlabs_tts_speed, 0.7–1.2)"
                type="number"
                value={ttsSpeed}
                on={setTtsSpeed}
              />
              <Field
                label="Фоновый шум (elevenlabs_bg_sound)"
                options={BG_SOUND_OPTIONS}
                value={bgSound}
                on={setBgSound}
              />
              <Field
                label="Громкость фона (elevenlabs_bg_volume, 0.01–0.40)"
                type="number"
                value={bgVolume}
                on={setBgVolume}
              />
              <Field
                label="Акустический пресет (elevenlabs_filter_preset)"
                options={FILTER_PRESETS}
                value={filterPreset}
                on={setFilterPreset}
              />
            </div>
            <div className="row">
              <Secondary
                disabled={previewing}
                on={() => void handlePreviewVoice()}
              >
                {previewing
                  ? "Генерация голоса…"
                  : "Прослушать голос ElevenLabs"}
              </Secondary>
            </div>
            {previewUrl && (
              <audio ref={audioRef} controls src={previewUrl} />
            )}
          </div>
        )}

        {tab === 1 && (
          <div className="stack">
            <div className="v-fields">
              <Field
                label="Активный провайдер телефонии (telephony_provider)"
                options={[
                  { id: "voximplant_ru", name: "Voximplant RU (облачная ОАТС)" },
                  {
                    id: "asterisk",
                    name: "Своя АТС Asterisk (ARI / свой телефон)",
                  },
                ]}
                value={telephonyProvider}
                on={(v) =>
                  setTelephonyProvider(
                    v === "asterisk" ? "asterisk" : "voximplant_ru",
                  )
                }
              />
            </div>

            {telephonyProvider === "voximplant_ru" ? (
              <div className="v-fields">
                <Field
                  label="Voximplant Account ID (voximplant_account_id)"
                  value={voxAccountId}
                  on={setVoxAccountId}
                />
                <Field
                  label="Voximplant API Key (voximplant_api_key)"
                  type="password"
                  badge={secretBadge("voximplant_api_key")}
                  placeholder={secretPlaceholder("voximplant_api_key")}
                  value={voxApiKey}
                  on={setVoxApiKey}
                />
                <Field
                  label="Voximplant Application ID (voximplant_application_id)"
                  value={voxApplicationId}
                  on={setVoxApplicationId}
                />
                <Field
                  label="Voximplant Rule ID (voximplant_rule_id)"
                  value={voxRuleId}
                  on={setVoxRuleId}
                />
                <Field
                  label="Voximplant Caller ID (voximplant_caller_id)"
                  value={voxCallerId}
                  on={setVoxCallerId}
                />
                <Field
                  label="Публичный URL вебхуков (public_webhook_base_url)"
                  value={publicWebhookBaseUrl}
                  on={setPublicWebhookBaseUrl}
                />
              </div>
            ) : (
              <div className="stack">
                <b>Своя АТС Asterisk (ARI / PJSIP)</b>
                <small>
                  Укажите ARI URL, логин и пароль из ari.conf. Для прямого
                  SIP-телефона оставьте SIP-транк пустым и задайте шаблон
                  канала, например PJSIP/{"{to}"} или PJSIP/100.
                </small>
                <div className="v-fields">
                  <Field
                    label="ARI URL (asterisk_ari_url)"
                    placeholder="http://127.0.0.1:8088/ari"
                    value={asteriskAriUrl}
                    on={setAsteriskAriUrl}
                  />
                  <Field
                    label="ARI Username (asterisk_ari_username)"
                    placeholder="zvonilka"
                    value={asteriskAriUsername}
                    on={setAsteriskAriUsername}
                  />
                  <Field
                    label="ARI Password (asterisk_ari_password)"
                    type="password"
                    badge={secretBadge("asterisk_ari_password")}
                    placeholder={secretPlaceholder("asterisk_ari_password")}
                    value={asteriskAriPassword}
                    on={setAsteriskAriPassword}
                  />
                  <Field
                    label="Stasis App (asterisk_stasis_app)"
                    placeholder="zvonilka-ai"
                    value={asteriskStasisApp}
                    on={setAsteriskStasisApp}
                  />
                  <Field
                    label="SIP-транк / GSM-шлюз (asterisk_sip_trunk)"
                    placeholder="gsm-gateway или пусто для прямого телефона"
                    value={asteriskSipTrunk}
                    on={setAsteriskSipTrunk}
                  />
                  <Field
                    label="Ваш номер / Caller ID (asterisk_caller_id)"
                    placeholder="+79991234567 или 100"
                    value={asteriskCallerId}
                    on={setAsteriskCallerId}
                  />
                  <Field
                    label="Dialplan-контекст (asterisk_context)"
                    placeholder="zvonilka-outbound"
                    value={asteriskContext}
                    on={setAsteriskContext}
                  />
                  <Field
                    label="Шаблон канала (asterisk_endpoint_template)"
                    placeholder="PJSIP/{to}@{trunk} или PJSIP/100"
                    value={asteriskEndpointTemplate}
                    on={setAsteriskEndpointTemplate}
                  />
                </div>
                <div className="stack">
                  <b>Тестовый звонок через Asterisk</b>
                  <div className="v-fields">
                    <Field
                      label="Номер или SIP-расширение для звонка (to)"
                      placeholder="+79991234567 или 100"
                      value={asteriskTo}
                      on={setAsteriskTo}
                    />
                    <Field
                      label="Переопределить канал (endpoint_override, опционально)"
                      placeholder="PJSIP/100"
                      value={asteriskEndpointOverride}
                      on={setAsteriskEndpointOverride}
                    />
                  </div>
                  <div className="row">
                    <Secondary
                      disabled={asteriskDialBusy || !asteriskTo.trim()}
                      on={() => void handleAsteriskDial()}
                    >
                      {asteriskDialBusy
                        ? "Звоним через Asterisk…"
                        : "Позвонить через Asterisk"}
                    </Secondary>
                    <Secondary
                      disabled={
                        asteriskHangupBusy ||
                        (!asteriskDialResult?.attempt_id &&
                          !asteriskDialResult?.channel_id)
                      }
                      on={() => void handleAsteriskHangup()}
                    >
                      {asteriskHangupBusy ? "Завершаем…" : "Завершить"}
                    </Secondary>
                  </div>
                  {asteriskDialResult && (
                    <Info
                      data={{
                        Режим: asteriskDialResult.mode || "—",
                        Провайдер: asteriskDialResult.provider || "asterisk",
                        "ID попытки": asteriskDialResult.attempt_id || "—",
                        "ID канала": asteriskDialResult.channel_id || "—",
                        Канал: asteriskDialResult.endpoint || "—",
                        Номер: asteriskDialResult.to || "—",
                        Сообщение:
                          asteriskDialResult.error ||
                          asteriskDialResult.message ||
                          (asteriskDialResult.ok
                            ? "Запрос принят"
                            : "Нет данных"),
                      }}
                    />
                  )}
                  {asteriskHangupNote && (
                    <div className="info">{asteriskHangupNote}</div>
                  )}
                </div>
              </div>
            )}

            <div className="row">
              <Secondary
                disabled={telephonyBusy}
                on={() => void handleConnectTelephony()}
              >
                {telephonyBusy
                  ? "Проверка соединения…"
                  : "Проверить соединение АТС"}
              </Secondary>
              <Secondary
                disabled={callerBusy}
                on={() => void handleLoadCallerIds()}
              >
                {callerBusy
                  ? "Загрузка номеров…"
                  : "Загрузить номера и телефоны"}
              </Secondary>
            </div>
            {telephonyNote && <div className="info">{telephonyNote}</div>}
            {callerInfo && (
              <Info
                data={{
                  Провайдер: callerInfo.provider,
                  Настроен: callerInfo.configured ? "Да" : "Нет",
                  "Номер по умолчанию": callerInfo.default_caller_id || "—",
                  "Доступные номера": (callerInfo.caller_ids ?? []).join(", ") || "—",
                }}
              />
            )}
            {telephonyProvider === "asterisk" && asteriskEndpoints && (
              <div className="stack">
                <b>SIP-телефоны и эндпоинты Asterisk</b>
                {asteriskEndpoints.message && (
                  <small>{asteriskEndpoints.message}</small>
                )}
                {asteriskEndpoints.error && (
                  <small className="err">{asteriskEndpoints.error}</small>
                )}
                {(asteriskEndpoints.endpoints ?? []).length === 0 ? (
                  <small>
                    Зарегистрированные SIP-телефоны и эндпоинты не найдены.
                  </small>
                ) : (
                  (asteriskEndpoints.endpoints ?? []).map((ep) => (
                    <div
                      className="line"
                      key={ep.endpoint || `${ep.technology}/${ep.resource}`}
                    >
                      <span>
                        <b>
                          {ep.endpoint ||
                            `${ep.technology}/${ep.resource}`}
                        </b>
                        <small>
                          {ep.technology} / {ep.resource}
                          {ep.channel_ids?.length
                            ? ` · каналов ${ep.channel_ids.length}`
                            : ""}
                        </small>
                      </span>
                      <StatusBadge
                        value={ep.state === "online" ? "answered" : "Отключён"}
                        label={
                          ep.state === "online"
                            ? "online"
                            : ep.state || "offline"
                        }
                      />
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        )}

        {tab === 2 && (
          <div className="stack">
            <small>
              Общий аккаунт по умолчанию (используется всеми ИИ-менеджерами, у которых не задан персональный профиль ниже):
            </small>
            <div className="v-fields">
              <Field
                label="Telegram Pyrogram Session String (пишет первым по +7 / @username)"
                type="password"
                badge={secretBadge("telegram_session_string")}
                placeholder={secretPlaceholder("telegram_session_string")}
                value={telegramSessionString}
                on={setTelegramSessionString}
              />
              <Field
                label="Telegram Bot Token (опционально, резервный)"
                type="password"
                badge={secretBadge("telegram_bot_token")}
                placeholder={secretPlaceholder("telegram_bot_token")}
                value={telegramBotToken}
                on={setTelegramBotToken}
              />
              <Field
                label="Telegram Default Chat ID (опционально)"
                value={telegramDefaultChatId}
                on={setTelegramDefaultChatId}
              />
              <Field
                label="Green-API Instance ID (whatsapp_instance_id)"
                value={whatsappInstanceId}
                on={setWhatsappInstanceId}
              />
              <Field
                label="Green-API Token (whatsapp_api_token)"
                type="password"
                badge={secretBadge("whatsapp_api_token")}
                placeholder={secretPlaceholder("whatsapp_api_token")}
                value={whatsappApiToken}
                on={setWhatsappApiToken}
              />
              <Field
                label="Green-API Host URL (опционально, напр. https://7103.api.greenapi.com)"
                value={whatsappApiUrl}
                on={setWhatsappApiUrl}
              />
              <Field
                label="SMTP Host (или smtp.resend.com)"
                placeholder="smtp.resend.com или smtp.yandex.ru"
                value={smtpHost}
                on={setSmtpHost}
              />
              <Field
                label="SMTP Пользователь (для Resend: resend)"
                placeholder="resend или you@yandex.ru"
                value={smtpUser}
                on={setSmtpUser}
              />
              <Field
                label="Email отправителя (From, напр. info@твой-домен.ru)"
                placeholder="zakupki@yourdomain.ru"
                value={smtpFromEmail}
                on={setSmtpFromEmail}
              />
              <Field
                label="SMTP Пароль / Resend API Key (re_...)"
                type="password"
                badge={secretBadge("smtp_password")}
                placeholder={secretPlaceholder("smtp_password")}
                value={smtpPassword}
                on={setSmtpPassword}
              />
              <Field
                label="Post-Call LLM Base URL"
                value={postcallLlmBaseUrl}
                on={setPostcallLlmBaseUrl}
              />
              <Field
                label="Post-Call LLM Model"
                value={postcallLlmModel}
                on={setPostcallLlmModel}
              />
              <Field
                label="Post-Call LLM API Key"
                type="password"
                badge={secretBadge("postcall_llm_api_key")}
                placeholder={secretPlaceholder("postcall_llm_api_key")}
                value={postcallLlmApiKey}
                on={setPostcallLlmApiKey}
              />
            </div>

            <article className="stack">
              <b>Персональные аккаунты менеджеров ({msgProfiles.length})</b>
              <small>
                Опционально: привяжите отдельный Telegram (Pyrogram) или WhatsApp (Green-API) к конкретному ИИ-менеджеру.
              </small>
              {msgProfiles.map((mp) => (
                <div key={mp.id} className="line">
                  <span>
                    <b>{mp.name}</b>
                    {mp.agent_id ? ` · агент ${mp.agent_id}` : ""} ·{" "}
                    {[
                      mp.telegram_configured ? `TG (${mp.telegram_mode})` : "",
                      mp.whatsapp_configured ? `WA (${mp.whatsapp_instance_id || mp.whatsapp_provider})` : "",
                      mp.email_configured ? `SMTP (${mp.smtp_user})` : "",
                    ]
                      .filter(Boolean)
                      .join(", ") || "пустой профиль"}
                  </span>
                  <Secondary
                    on={() => {
                      void backendApi
                        .deleteMessagingProfile(mp.id)
                        .then(() => {
                          setMsgProfiles((prev) => prev.filter((x) => x.id !== mp.id));
                          toast.success("Профиль удалён");
                        })
                        .catch(() => toast.error("Не удалось удалить профиль"));
                    }}
                  >
                    Удалить
                  </Secondary>
                </div>
              ))}
              <div className="v-fields">
                <Field label="Название профиля менеджера" value={newProfName} on={setNewProfName} />
                <Field
                  label="Привязать к ИИ-менеджеру"
                  options={(agents ?? []).filter((a) => !a.archived)}
                  value={newProfAgent}
                  on={setNewProfAgent}
                />
                <Field
                  label="Pyrogram Session String менеджера"
                  type="password"
                  value={newProfTgSession}
                  on={setNewProfTgSession}
                />
                <Field
                  label="Green-API Instance ID менеджера"
                  value={newProfWaInstance}
                  on={setNewProfWaInstance}
                />
                <Field
                  label="Green-API Token менеджера"
                  type="password"
                  value={newProfWaToken}
                  on={setNewProfWaToken}
                />
              </div>
              <Secondary
                disabled={!newProfName.trim()}
                on={() => {
                  void backendApi
                    .createMessagingProfile({
                      name: newProfName.trim(),
                      agent_id: newProfAgent || null,
                      telegram_session_string: newProfTgSession.trim() || undefined,
                      whatsapp_instance_id: newProfWaInstance.trim() || undefined,
                      whatsapp_api_token: newProfWaToken.trim() || undefined,
                    })
                    .then((created) => {
                      setMsgProfiles((prev) => [...prev, created]);
                      setNewProfName("");
                      setNewProfTgSession("");
                      setNewProfWaInstance("");
                      setNewProfWaToken("");
                      toast.success("Персональный аккаунт менеджера создан");
                    })
                    .catch((e) =>
                      toast.error(e instanceof Error ? e.message : "Ошибка создания профиля"),
                    );
                }}
              >
                Добавить персональный аккаунт менеджера
              </Secondary>
            </article>
          </div>
        )}

        <B
          type="button"
          className="w-full"
          disabled={saving}
          onClick={() => void handleSave()}
        >
          {saving ? "Сохранение…" : "Сохранить настройки на сервере"}
        </B>
      </form>
    </Panel>
  );
}
