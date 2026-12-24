import { useCallback, useEffect, useRef, useState } from "react";
import type {
  Conversation,
  DisconnectionDetails,
  MessagePayload,
  Mode,
} from "@elevenlabs/client";
import { B, Info, Link } from "@/components/shared/common";
import { Check, Field, Secondary, StatusBadge } from "@/features/fields";
import { duration } from "@/entities/model";
import { useDB } from "@/stores/useDB";
import {
  backendApi,
  type BackendToolExecuteResponse,
  type BackendTranscriptTurn,
  type WebRtcSessionResponse,
} from "@/services/backendApi";
import { OfficeFoleyEngine } from "@/services/officeAmbience";
import { toast } from "sonner";

const BUILTIN_CLIENT_TOOLS = [
  "search_knowledge_base",
  "upsert_offer_item",
  "schedule_callback",
  "send_followup_message",
  "check_market_quotations",
  "reserve_elevator_slot",
] as const;

const SIMULATIONS = [
  {
    scenario: "agro_multi_item_correction",
    label: "agro_multi_item_correction · 1:N Агро (2 культуры + правка цены)",
  },
  {
    scenario: "slot_conflict_409",
    label: "slot_conflict_409 · Слот 409 Conflict + замена",
  },
  {
    scenario: "callback_evening",
    label: "callback_evening · Перезвонить вечером",
  },
  {
    scenario: "refusal_do_not_call",
    label: "refusal_do_not_call · Отказ → База менеджера",
  },
] as const;

type CallPhase = "idle" | "preparing" | "connected" | "completing" | "completed";

export interface LiveVoiceBenchProps {
  campaignId?: string;
  agentName?: string;
  onCallFinished?: () => void;
}

function normalizeToolParameters(raw: unknown): Record<string, unknown> {
  if (!raw) return {};
  if (typeof raw === "string") {
    try {
      const parsed = JSON.parse(raw) as unknown;
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
      return { value: parsed };
    } catch {
      return { raw };
    }
  }
  if (typeof raw === "object" && !Array.isArray(raw)) {
    return raw as Record<string, unknown>;
  }
  return { value: raw };
}

export function LiveVoiceBench({
  campaignId = "agro-procurement-default",
  agentName,
  onCallFinished,
}: LiveVoiceBenchProps) {
  const [supplierName, setSupplierName] = useState("ИП Иванов");
  const [phone, setPhone] = useState("+79991234567");
  const [freshCall, setFreshCall] = useState(true);
  const [deskFoleyEnabled, setDeskFoleyEnabled] = useState(true);
  const [agentEndedCall, setAgentEndedCall] = useState(false);

  const [callPhase, setCallPhase] = useState<CallPhase>("idle");
  const [agentMode, setAgentMode] = useState<Mode>("listening");
  const [micMuted, setMicMuted] = useState(false);
  const [activeAttemptId, setActiveAttemptId] = useState<string | null>(null);
  const [completedAttemptId, setCompletedAttemptId] = useState<string | null>(
    null,
  );
  const [connectionTransport, setConnectionTransport] = useState<
    "webrtc" | "websocket" | null
  >(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [bargeInCount, setBargeInCount] = useState(0);
  const [callError, setCallError] = useState<string | null>(null);
  const [liveTranscript, setLiveTranscript] = useState<BackendTranscriptTurn[]>(
    [],
  );
  const [liveToolCalls, setLiveToolCalls] = useState<
    BackendToolExecuteResponse[]
  >([]);
  const [simulatingScenario, setSimulatingScenario] = useState<string | null>(
    null,
  );
  const [syncingAgent, setSyncingAgent] = useState(false);

  const conversationRef = useRef<Conversation | null>(null);
  const foleyRef = useRef<OfficeFoleyEngine | null>(null);
  const callStartPerfRef = useRef(0);
  const attemptIdRef = useRef<string | null>(null);
  const elevenConvIdRef = useRef<string | null>(null);
  const transcriptRef = useRef<BackendTranscriptTurn[]>([]);
  const toolCallsRef = useRef<BackendToolExecuteResponse[]>([]);
  const finalizedAttemptsRef = useRef<Set<string>>(new Set());
  const connectionSeqRef = useRef(0);
  const startingSeqRef = useRef<number | null>(null);

  useEffect(() => {
    if (callPhase !== "connected") return;
    const timer = window.setInterval(() => {
      const sec = Math.max(
        0,
        Math.floor((performance.now() - callStartPerfRef.current) / 1000),
      );
      setElapsedSec(sec);
    }, 500);
    return () => window.clearInterval(timer);
  }, [callPhase]);

  useEffect(() => {
    return () => {
      foleyRef.current?.stop();
      foleyRef.current = null;
      if (conversationRef.current) {
        void conversationRef.current.endSession().catch(() => {});
        conversationRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    foleyRef.current?.setEnabled(deskFoleyEnabled);
  }, [deskFoleyEnabled]);

  const finalizeActiveCall = useCallback(
    async (
      attemptId: string | null,
      forcedTechStatus?: "failed" | "no_answer" | "answered",
    ) => {
      if (!attemptId || finalizedAttemptsRef.current.has(attemptId)) {
        return;
      }
      finalizedAttemptsRef.current.add(attemptId);
      foleyRef.current?.stop();
      setCallPhase("completing");

      const convId =
        conversationRef.current?.getId?.() || elevenConvIdRef.current || null;
      conversationRef.current = null;

      try {
        const hasUserTurn = transcriptRef.current.some(
          (turn) => turn.role === "user" && turn.text.trim().length > 0,
        );
        const hasTools = toolCallsRef.current.length > 0;
        const resolvedTechStatus =
          forcedTechStatus ??
          (hasUserTurn || hasTools ? "answered" : "no_answer");

        await backendApi.completeCall(attemptId, {
          elevenlabs_conversation_id: convId,
          tech_status: resolvedTechStatus,
          transcript: transcriptRef.current,
        });

        const ws = await backendApi.getWorkspace().catch(() => null);
        if (ws?.db) useDB.setState({ d: ws.db });

        setCompletedAttemptId(attemptId);
        setCallPhase("completed");
        onCallFinished?.();
      } catch (err) {
        setCallError(
          err instanceof Error
            ? `Ошибка запуска Контура 2 (/complete): ${err.message}`
            : "Не удалось завершить обработку звонка в Контуре 2",
        );
        setCallPhase("idle");
      }
    },
    [onCallFinished],
  );

  const handleStartWebRtcCall = async () => {
    setCallError(null);
    setAgentEndedCall(false);
    setCallPhase("preparing");
    setMicMuted(false);
    setAgentMode("listening");
    setElapsedSec(0);
    setBargeInCount(0);
    setLiveTranscript([]);
    setLiveToolCalls([]);
    setActiveAttemptId(null);
    setCompletedAttemptId(null);
    setConnectionTransport(null);
    transcriptRef.current = [];
    toolCallsRef.current = [];
    elevenConvIdRef.current = null;
    connectionSeqRef.current += 1;
    startingSeqRef.current = null;

    // Flush current UI workspace to backend so drafts are compiled on FastAPI.
    await backendApi.saveWorkspace(useDB.getState().d).catch(() => {});

    // 1. Request microphone permission.
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error(
          "Браузер не поддерживает navigator.mediaDevices.getUserMedia (требуется localhost или HTTPS).",
        );
      }
      const preflightStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      preflightStream.getTracks().forEach((track) => track.stop());
    } catch (err) {
      setCallPhase("idle");
      setCallError(
        err instanceof Error
          ? `Доступ к микрофону отклонён или недоступен: ${err.message}`
          : "Не удалось получить доступ к микрофону.",
      );
      return;
    }

    // 2. Create the WebRTC session on the backend.
    let session;
    try {
      session = await backendApi.createWebRtcSession({
        campaign_id: campaignId,
        supplier_name: supplierName.trim() || "ИП Иванов",
        phone: phone.trim() || "+79991234567",
        auto_sync: true,
        fresh_call: freshCall,
      });
    } catch (err) {
      setCallPhase("idle");
      setCallError(
        err instanceof Error
          ? `Ошибка создания WebRTC-сессии: ${err.message}`
          : "Не удалось создать сессию звонка на бэкенде",
      );
      return;
    }

    if (
      session.mode !== "live" ||
      (!session.conversation_token && !session.signed_url)
    ) {
      const sessionError = (
        session as WebRtcSessionResponse & { error?: string | null }
      );
      setCallPhase("idle");
      setCallError(
        sessionError.message ||
          sessionError.error ||
          "Бэкенд не вернул токен ElevenLabs. Проверьте ключ ElevenLabs в настройках сервера или запустите демо-сценарий.",
      );
      return;
    }

    const attemptId = session.attempt_id;
    attemptIdRef.current = attemptId;
    setActiveAttemptId(attemptId);
    callStartPerfRef.current = performance.now();

    // 3. Build clientTools dynamically, proxying to POST /api/tools/execute.
    const legacySession = session as WebRtcSessionResponse & {
      client_tools?: string[];
    };
    const allToolNames = Array.from(
      new Set([
        ...BUILTIN_CLIENT_TOOLS,
        ...(session.registered_client_tools || []),
        ...(legacySession.client_tools || []),
      ]),
    );

    const clientTools: Record<
      string,
      (rawParameters: unknown) => Promise<string>
    > = {};

    for (const toolName of allToolNames) {
      clientTools[toolName] = async (rawParameters: unknown): Promise<string> => {
        const parameters = normalizeToolParameters(rawParameters);
        try {
          if (
            toolName === "upsert_offer_item" ||
            toolName === "schedule_callback" ||
            toolName === "send_followup_message"
          ) {
            foleyRef.current?.playTypingBurst(4);
          } else {
            foleyRef.current?.playMouseLookup();
          }
          const res = await backendApi.executeTool({
            attempt_id: attemptId,
            campaign_id: session.campaign_id || campaignId,
            tool_name: toolName,
            parameters,
          });

          toolCallsRef.current = [...toolCallsRef.current, res];
          setLiveToolCalls(toolCallsRef.current);

          return res.agent_text || JSON.stringify(res.result ?? {});
        } catch (err) {
          const errMsg =
            err instanceof Error
              ? err.message
              : "Ошибка вызова серверного инструмента";
          const failedLog: BackendToolExecuteResponse = {
            tool_call_id: `err_${Date.now()}`,
            tool_name: toolName,
            ok: false,
            http_status: 500,
            conflict: false,
            idempotency_key: null,
            deduplicated: false,
            latency_ms: 0,
            result: { error: errMsg },
            agent_text: `ERROR: ${errMsg}`,
          };
          toolCallsRef.current = [...toolCallsRef.current, failedLog];
          setLiveToolCalls(toolCallsRef.current);
          return failedLog.agent_text;
        }
      };
    }

    const makeCallbacks = (
      seq: number,
      transport: "webrtc" | "websocket",
    ) => ({
      clientTools,
      onConnect: ({ conversationId }: { conversationId: string }) => {
        if (seq !== connectionSeqRef.current) return;
        startingSeqRef.current = null;
        elevenConvIdRef.current = conversationId;
        callStartPerfRef.current = performance.now();
        setConnectionTransport(transport);
        if (!foleyRef.current) {
          foleyRef.current = new OfficeFoleyEngine();
        }
        foleyRef.current.start({ enabled: deskFoleyEnabled });
        setCallPhase("connected");
      },
      onModeChange: ({ mode }: { mode: Mode }) => {
        if (seq !== connectionSeqRef.current) return;
        setAgentMode(mode);
      },
      onInterruption: () => {
        if (seq !== connectionSeqRef.current) return;
        setBargeInCount((count) => count + 1);
      },
      onMessage: (payload: MessagePayload) => {
        if (seq !== connectionSeqRef.current) return;
        const text = payload.message?.trim();
        if (!text) return;
        const role: BackendTranscriptTurn["role"] =
          payload.role === "user" || payload.source === "user"
            ? "user"
            : "agent";
        const timestamp_sec = Number(
          Math.max(
            0,
            (performance.now() - callStartPerfRef.current) / 1000,
          ).toFixed(1),
        );
        const turn: BackendTranscriptTurn = { role, text, timestamp_sec };
        transcriptRef.current = [...transcriptRef.current, turn];
        setLiveTranscript(transcriptRef.current);
      },
      onUnhandledClientToolCall: (toolCall: {
        tool_name?: string;
        tool_call_id?: string;
      }) => {
        if (seq !== connectionSeqRef.current) return;
        setCallError(
          `Агент вызвал незарегистрированный инструмент "${toolCall.tool_name || "unknown"}" (${toolCall.tool_call_id || "no-id"}). Синхронизируйте агента повторно.`,
        );
      },
      onError: (message: string) => {
        if (seq !== connectionSeqRef.current) return;
        setCallError(`Ошибка сессии ElevenLabs: ${message}`);
      },
      onDisconnect: (details: DisconnectionDetails) => {
        if (seq !== connectionSeqRef.current) return;
        if (startingSeqRef.current === seq) return;
        const info = (details ?? {}) as {
          reason?: string;
          message?: string;
          closeCode?: number;
          closeReason?: string;
          context?: { reason?: string; code?: number };
        };
        if (info.reason === "agent") {
          setAgentEndedCall(true);
          void finalizeActiveCall(attemptId);
          return;
        }
        const elapsedMs = performance.now() - callStartPerfRef.current;
        const isImmediateDrop =
          info.reason === "error" ||
          (info.reason !== "user" &&
            transcriptRef.current.length === 0 &&
            elapsedMs < 4000);
        if (isImmediateDrop) {
          const codeValue = info.closeCode ?? info.context?.code;
          const codePart = codeValue ? ` (код ${codeValue})` : "";
          const reasonPart =
            info.message ||
            info.closeReason ||
            "сервер ElevenLabs отклонил инициализацию звонка";
          setCallError(
            `Звонок сразу сброшен ElevenLabs${codePart}: ${reasonPart}. Проверьте остаток кредитов ElevenLabs в настройках сервера.`,
          );
          void finalizeActiveCall(attemptId, "failed");
          return;
        }
        void finalizeActiveCall(attemptId);
      },
    });

    // 4. Start @elevenlabs/client session: WebRTC first, then WebSocket fallback.
    try {
      const sdk = await import("@elevenlabs/client");
      const Conv = sdk.Conversation ?? sdk.VoiceConversation;
      let conv: Conversation;
      if (session.conversation_token) {
        const webrtcSeq = ++connectionSeqRef.current;
        startingSeqRef.current = webrtcSeq;
        setConnectionTransport("webrtc");
        try {
          conv = await Conv.startSession({
            conversationToken: session.conversation_token,
            connectionType: "webrtc",
            dynamicVariables: session.dynamic_variables,
            ...makeCallbacks(webrtcSeq, "webrtc"),
          });
        } catch (webrtcErr) {
          if (!session.signed_url) throw webrtcErr;
          const websocketSeq = ++connectionSeqRef.current;
          startingSeqRef.current = websocketSeq;
          setConnectionTransport("websocket");
          conv = await Conv.startSession({
            signedUrl: session.signed_url,
            connectionType: "websocket",
            dynamicVariables: session.dynamic_variables,
            ...makeCallbacks(websocketSeq, "websocket"),
          });
        }
      } else {
        const websocketSeq = ++connectionSeqRef.current;
        startingSeqRef.current = websocketSeq;
        setConnectionTransport("websocket");
        conv = await Conv.startSession({
          signedUrl: session.signed_url!,
          connectionType: "websocket",
          dynamicVariables: session.dynamic_variables,
          ...makeCallbacks(websocketSeq, "websocket"),
        });
      }

      conversationRef.current = conv;
      const maybeId = conv.getId?.();
      if (maybeId) {
        elevenConvIdRef.current = maybeId;
      }
      setCallPhase("connected");
    } catch (err) {
      connectionSeqRef.current += 1;
      startingSeqRef.current = null;
      foleyRef.current?.stop();
      setCallPhase("idle");
      setCallError(
        err instanceof Error
          ? `Не удалось установить соединение с ElevenLabs: ${err.message}`
          : "Ошибка запуска Conversation.startSession",
      );
    }
  };

  const handleToggleMute = () => {
    const conv = conversationRef.current;
    if (!conv) return;
    const next = !micMuted;
    conv.setMicMuted(next);
    setMicMuted(next);
  };

  const handleSyncAgent = async () => {
    setSyncingAgent(true);
    try {
      await backendApi.syncCampaignAgent(campaignId);
      toast.success("Агент синхронизирован с ElevenLabs");
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "Ошибка синхронизации агента с ElevenLabs";
      setCallError(message);
      toast.error(message);
    } finally {
      setSyncingAgent(false);
    }
  };

  const handleHangup = async () => {
    const currentAttempt = attemptIdRef.current;
    const conv = conversationRef.current;
    if (conv) {
      try {
        await conv.endSession();
      } catch {
        // Ignore socket close errors and still run Contour 2 completion.
      }
    }
    await finalizeActiveCall(currentAttempt);
  };

  const handleSimulate = async (scenario: string) => {
    setCallError(null);
    setSimulatingScenario(scenario);
    try {
      await backendApi.simulateCall(scenario, campaignId);
      const ws = await backendApi.getWorkspace().catch(() => null);
      if (ws?.db) useDB.setState({ d: ws.db });
      toast.success(`Сценарий ${scenario} выполнен`);
    } catch (err) {
      const message =
        err instanceof Error
          ? `Ошибка симуляции сценария: ${err.message}`
          : "Не удалось выполнить симуляцию звонка";
      setCallError(message);
      toast.error(message);
    } finally {
      setSimulatingScenario(null);
    }
  };

  const isCallActive = callPhase === "connected";
  const isBusy =
    callPhase === "preparing" ||
    callPhase === "completing" ||
    simulatingScenario !== null;

  return (
    <div className="stack">
      <div className="line">
        <div className="stack">
          <h2>Живой WebRTC-стенд</h2>
          <p>
            {agentName
              ? `Разговор с агентом ${agentName} через микрофон браузера и серверный прокси инструментов.`
              : "Разговор с голосовым ИИ через микрофон браузера и серверный прокси инструментов."}
          </p>
        </div>
        <div className="row">
          {activeAttemptId && (
            <StatusBadge value="active" label={`Сессия · ${activeAttemptId}`} />
          )}
          {isCallActive && connectionTransport && (
            <StatusBadge
              value={connectionTransport === "webrtc" ? "answered" : "active"}
              label={
                connectionTransport === "webrtc" ? "WebRTC" : "WebSocket"
              }
            />
          )}
          {isCallActive && (
            <StatusBadge value="active" label={duration(elapsedSec)} />
          )}
        </div>
      </div>

      {!isCallActive && (
        <>
          <div className="v-fields">
            <Field
              label="Предприятие / адресат"
              value={supplierName}
              on={setSupplierName}
            />
            <Field
              label="Телефон (контекст)"
              value={phone}
              on={setPhone}
            />
          </div>
          <div className="row">
            <Check
              label="Чистый тест (без памяти прошлых тестов)"
              checked={freshCall}
              on={setFreshCall}
            />
            <Check
              label="Микро-звуки рабочего стола (клавиатура / офис)"
              checked={deskFoleyEnabled}
              on={setDeskFoleyEnabled}
            />
          </div>
        </>
      )}

      <div className="row">
        {!isCallActive ? (
          <B
            onClick={() => void handleStartWebRtcCall()}
            disabled={isBusy}
          >
            {callPhase === "preparing"
              ? "Подключение WebRTC…"
              : callPhase === "completing"
                ? "Контур 2 обрабатывает…"
                : "Позвонить через микрофон браузера"}
          </B>
        ) : (
          <>
            <Secondary on={handleToggleMute}>
              {micMuted ? "Включить микрофон" : "Выключить микрофон"}
            </Secondary>
            <Secondary
              on={() => void handleSyncAgent()}
              disabled={syncingAgent}
            >
              {syncingAgent ? "Синхронизация…" : "Синхронизировать агента"}
            </Secondary>
            <B variant="destructive" onClick={() => void handleHangup()}>
              Завершить разговор
            </B>
          </>
        )}
        {!isCallActive && (
          <Secondary
            on={() => void handleSyncAgent()}
            disabled={syncingAgent || isBusy}
          >
            {syncingAgent ? "Синхронизация…" : "Синхронизировать агента"}
          </Secondary>
        )}
      </div>

      {isCallActive && (
        <div className="stack">
          <div className="row">
            <StatusBadge
              value={agentMode === "speaking" ? "answered" : "active"}
              label={
                agentMode === "speaking" ? "Говорит ИИ" : "Слушает вас"
              }
            />
            {connectionTransport && (
              <StatusBadge
                value={connectionTransport === "webrtc" ? "answered" : "active"}
                label={
                  connectionTransport === "webrtc" ? "WebRTC" : "WebSocket"
                }
              />
            )}
            <StatusBadge value="active" label={duration(elapsedSec)} />
            {bargeInCount > 0 && (
              <StatusBadge
                value="warning"
                label={`Перебиваний: ${bargeInCount}`}
              />
            )}
          </div>
          <Info
            data={{
              Сессия: activeAttemptId || "—",
              Агент: agentName || "ИИ-менеджер",
              Режим: agentMode === "speaking" ? "Говорит ИИ" : "Слушает вас",
              Перебиваний: bargeInCount,
              Транспорт: connectionTransport
                ? connectionTransport.toUpperCase()
                : "—",
            }}
          />
        </div>
      )}

      {callPhase === "preparing" && (
        <p role="status">Подготовка звонка: сохраняем черновик и подключаемся к ElevenLabs…</p>
      )}

      {callPhase === "completing" && (
        <p role="status">
          Звонок завершён. Запущена постобработка Контура 2: позиции 1:N,
          Provenance-цитаты и расчёт воронки…
        </p>
      )}

      {agentEndedCall && callPhase === "completed" && (
        <p>
          Робот самостоятельно завершил звонок (end_call) и передал данные в
          Контур 2.
        </p>
      )}

      {callError && (
        <p className="err" role="alert">
          {callError}
        </p>
      )}

      {callPhase === "completed" && completedAttemptId && (
        <article className="stack">
          <div className="line">
            <h2>Итог разговора</h2>
            <StatusBadge value="answered" label="Обработано" />
          </div>
          <Info
            data={{
              Сессия: completedAttemptId,
              Агент: agentName || "ИИ-менеджер",
              Транспорт: connectionTransport
                ? connectionTransport.toUpperCase()
                : "—",
              "Реплик в транскрипте": liveTranscript.length,
              "Вызовов инструментов": liveToolCalls.length,
            }}
          />
          <audio
            controls
            src={"/api/calls/" + completedAttemptId + "/audio"}
          />
          <div className="row">
            <Link
              className="ref"
              to={"/calls/" + completedAttemptId}
            >
              Открыть карточку разговора в Журнале
            </Link>
          </div>
        </article>
      )}

      {(liveTranscript.length > 0 || liveToolCalls.length > 0) && (
        <div className="two">
          <article className="stack">
            <h3>Транскрипт</h3>
            {liveTranscript.length === 0 ? (
              <p>Пока нет реплик.</p>
            ) : (
              liveTranscript.map((turn, index) => (
                <div className="info" key={index}>
                  <small>
                    {duration(Math.floor(turn.timestamp_sec))} ·{" "}
                    {turn.role === "user" ? "Вы" : "ИИ"}
                  </small>
                  <p>{turn.text}</p>
                </div>
              ))
            )}
          </article>
          <article className="stack">
            <h3>Вызовы инструментов</h3>
            {liveToolCalls.length === 0 ? (
              <p>Пока нет вызовов.</p>
            ) : (
              liveToolCalls.map((toolCall, index) => (
                <div
                  className="info"
                  key={toolCall.tool_call_id || index}
                >
                  <div className="line">
                    <b>{toolCall.tool_name}</b>
                    <StatusBadge
                      value={toolCall.ok ? "answered" : "failed"}
                      label={
                        (toolCall.ok ? "OK" : "Ошибка") +
                        (toolCall.http_status
                          ? ` · ${toolCall.http_status}`
                          : "")
                      }
                    />
                  </div>
                  {toolCall.conflict && (
                    <small>Конфликт 409 · предложены альтернативы</small>
                  )}
                  {toolCall.agent_text && <p>{toolCall.agent_text}</p>}
                </div>
              ))
            )}
          </article>
        </div>
      )}

      <details>
        <summary>Быстрые серверные демо-сценарии Контура 2</summary>
        <div className="stack">
          <p>
            Прогоняют реальные сценарии через серверный tool_executor и
            postcall_service без микрофона и расхода кредитов ElevenLabs.
          </p>
          <div className="row">
            {SIMULATIONS.map(({ scenario, label }) => (
              <Secondary
                key={scenario}
                disabled={isCallActive || isBusy}
                on={() => void handleSimulate(scenario)}
              >
                {simulatingScenario === scenario ? "Выполняется…" : label}
              </Secondary>
            ))}
          </div>
        </div>
      </details>
    </div>
  );
}
