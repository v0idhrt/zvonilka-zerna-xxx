import { useEffect, useRef, useState } from "react";
import type { VoiceConversation } from "@elevenlabs/client";
import { useNavigate } from "react-router-dom";
import { B, Link, Select } from "@/components/shared/common";
import { DisclosureSummary } from "@/components/ui/disclosure";
import { Check, Field } from "./fields";
import { PhoneCall, PhoneOff } from "@/components/ui/icons";
import {
  VoiceApiError,
  explain,
  webrtcSessionFull,
  hasSecureApi,
} from "@/services/voiceApi";
import { backendApi, type BackendTranscriptTurn } from "@/services/backendApi";
import { OfficeFoleyEngine } from "@/services/officeAmbience";
import { refreshWorkspace, useDB } from "@/stores/useDB";
import { LiveVoiceBench } from "./LiveVoiceBench";

const BUILTIN_TOOLS = [
  "search_knowledge_base",
  "upsert_offer_item",
  "schedule_callback",
  "send_followup_message",
  "check_market_quotations",
  "reserve_elevator_slot",
] as const;

type Line = { key: string; who: string; text: string };
type Run = {
  controller: AbortController;
  session?: VoiceConversation;
  attemptId?: string;
  campaignId?: string;
  startedAtPerf: number;
  turns: BackendTranscriptTurn[];
  finalized?: boolean;
};

function normalizeToolParams(raw: unknown): Record<string, unknown> {
  if (!raw) return {};
  if (typeof raw === "string") {
    try {
      const parsed = JSON.parse(raw) as unknown;
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed))
        return parsed as Record<string, unknown>;
      return { value: parsed };
    } catch {
      return { raw };
    }
  }
  if (typeof raw === "object" && !Array.isArray(raw))
    return raw as Record<string, unknown>;
  return { value: raw };
}

export function VoiceTest({
  campaign,
  selected,
  campaigns,
  onText,
}: {
  selected: string;
  campaigns: { id: string; name?: string }[];
  campaign: string;
  onText: () => void;
}) {
  const navigate = useNavigate();
  const backendOnline = useDB((s) => s.backendOnline);
  const [id, identify] = useState(campaign);
  const [approved, allow] = useState(false);
  const [phase, setPhase] = useState<"idle" | "connecting" | "live" | "ending" | "ended">("idle");
  const [muted, mute] = useState(false);
  const [speaking, speak] = useState(false);
  const [error, fail] = useState("");
  const [lines, transcript] = useState<Line[]>([]);
  const [conversation, record] = useState("");
  const [completedAttempt, setCompletedAttempt] = useState("");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const current = useRef<Run | null>(null);
  const foleyRef = useRef<OfficeFoleyEngine | null>(null);
  const supported =
    hasSecureApi &&
    window.isSecureContext &&
    typeof navigator.mediaDevices?.getUserMedia === "function" &&
    typeof window.RTCPeerConnection === "function";
  const active = phase === "connecting" || phase === "live" || phase === "ending";
  const log = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = log.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lines]);

  function finalizeBackendAttempt(run: Run | null, convId?: string) {
    if (!run || !run.attemptId || run.finalized) return;
    run.finalized = true;
    foleyRef.current?.stop();
    const attemptId = run.attemptId;
    const resolvedConvId = convId || run.session?.getId?.() || null;
    const hasUser = run.turns.some((t) => t.role === "user" && t.text.trim().length > 0);
    void backendApi
      .completeCall(attemptId, {
        elevenlabs_conversation_id: resolvedConvId,
        tech_status: hasUser ? "answered" : "no_answer",
        transcript: run.turns,
      })
      .then(() => {
        setCompletedAttempt(attemptId);
        return refreshWorkspace();
      })
      .catch(() => {});
  }

  useEffect(() => {
    function leave() {
      const run = current.current;
      current.current = null;
      foleyRef.current?.stop();
      foleyRef.current = null;
      run?.controller.abort();
      if (run?.attemptId) finalizeBackendAttempt(run);
      void run?.session?.endSession().catch(() => {});
    }
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, []);

  async function start() {
    if (current.current || !approved || !id.trim()) return;
    const run: Run = {
      controller: new AbortController(),
      startedAtPerf: performance.now(),
      turns: [],
    };
    current.current = run;
    const valid = () => current.current === run;
    setPhase("connecting");
    fail("");
    transcript([]);
    mute(false);
    speak(false);
    record("");
    setCompletedAttempt("");
    try {
      if (useDB.getState().backendOnline) {
        await backendApi.saveWorkspace(useDB.getState().d).catch(() => {});
      }
      const sdk = await import("@elevenlabs/client");
      if (!valid()) return;
      const sessionMeta = await webrtcSessionFull(id.trim(), run.controller.signal);
      if (!valid()) return;

      run.attemptId = sessionMeta.attempt_id;
      run.campaignId = sessionMeta.campaign_id || id.trim();
      run.startedAtPerf = performance.now();

      const extraSessionOpts: Record<string, unknown> = {};
      if (sessionMeta.attempt_id) {
        const foley = new OfficeFoleyEngine();
        foley.start({ enabled: true });
        foleyRef.current = foley;

        if (sessionMeta.dynamic_variables) {
          extraSessionOpts.dynamicVariables = sessionMeta.dynamic_variables;
        }
        const toolNames = [
          ...new Set([
            ...BUILTIN_TOOLS,
            ...(sessionMeta.registered_client_tools || []),
          ]),
        ];
        const clientTools: Record<string, (raw: unknown) => Promise<string>> = {};
        for (const toolName of toolNames) {
          clientTools[toolName] = async (rawParams: unknown) => {
            if (
              toolName === "upsert_offer_item" ||
              toolName === "schedule_callback" ||
              toolName === "send_followup_message"
            ) {
              foleyRef.current?.playTypingBurst(5);
            } else {
              foleyRef.current?.playMouseLookup();
            }
            const res = await backendApi.executeTool({
              attempt_id: sessionMeta.attempt_id,
              campaign_id: run.campaignId || id.trim(),
              tool_name: toolName,
              parameters: normalizeToolParams(rawParams),
            });
            return res.agent_text || JSON.stringify(res.result ?? {});
          };
        }
        extraSessionOpts.clientTools = clientTools;
      }

      const session = await sdk.VoiceConversation.startSession({
        conversationToken: sessionMeta.token,
        connectionType: "webrtc",
        ...extraSessionOpts,
        onMessage: ({ role, message, event_id, response_id }) => {
          if (!valid() || !message) return;
          const key = role + "-" + (response_id || event_id);
          const entry = { key, who: role === "agent" ? "Агент" : "Вы", text: message };
          transcript((previous) =>
            previous.some((line) => line.key === key)
              ? previous.map((line) => (line.key === key ? entry : line))
              : [...previous, entry],
          );
          const sec = Math.max(0, Math.round((performance.now() - run.startedAtPerf) / 100) / 10);
          run.turns.push({
            role: role === "agent" ? "agent" : "user",
            text: message,
            timestamp_sec: sec,
          });
        },
        onModeChange: ({ mode }) => {
          if (valid()) speak(mode === "speaking");
        },
        onError: () => {
          if (valid()) fail("Ошибка голосового канала. Проверьте сеть и доступ к микрофону.");
        },
        onDisconnect: ({ reason }) => {
          if (!valid()) return;
          const finishedRun = current.current;
          current.current = null;
          finalizeBackendAttempt(finishedRun);
          setPhase("ended");
          allow(false);
          if (reason === "error") fail("Связь с агентом прервана. Можно начать новый разговор.");
        },
      });
      if (!valid()) {
        foleyRef.current?.stop();
        await session.endSession();
        return;
      }
      run.session = session;
      record(session.getId());
      setPhase("live");
    } catch (e) {
      foleyRef.current?.stop();
      if (!valid()) return;
      current.current = null;
      setPhase("idle");
      allow(false);
      fail(
        e instanceof VoiceApiError
          ? explain(e)
          : e instanceof Error && e.name === "NotAllowedError"
            ? "Разрешите доступ к микрофону в браузере и повторите тест."
            : "Не удалось открыть WebRTC. Проверьте API, микрофон и подключение к сети.",
      );
    }
  }

  async function stop() {
    const run = current.current;
    if (!run) return;
    run.controller.abort();
    current.current = null;
    foleyRef.current?.stop();
    allow(false);
    if (!run.session) {
      setPhase("idle");
      return;
    }
    const convId = run.session.getId?.();
    setPhase("ending");
    try {
      await run.session.endSession();
    } catch {
      fail("Ошибка завершения. Проверьте состояние сеанса на сервере.");
    } finally {
      finalizeBackendAttempt(run, convId);
      setPhase("ended");
    }
  }

  function toggleMic() {
    const session = current.current?.session;
    if (!session) return;
    try {
      session.setMicMuted(!muted);
      mute(!muted);
    } catch {
      fail("Не удалось переключить микрофон.");
    }
  }

  return (
    <div className="stack">
      <article className="voice-test">
        <div className="line">
          <h2>Разговор через микрофон</h2>
          <span>ElevenLabs WebRTC</span>
        </div>
        {!active && (
          <>
            <label className="v-field">
              <span>Кампания</span>
              <Select
                required
                label="Кампания"
                opts={campaigns}
                v={selected}
                on={(v) => {
                  allow(false);
                  navigate("/campaigns/" + v + "?test=voice");
                }}
              />
            </label>
            <p>Для разговора используется версия на сервере. Изменения локального черновика не передаются.</p>
            <details>
              <DisclosureSummary>Дополнительные настройки</DisclosureSummary>
              <Field
                label="ID кампании на сервере"
                value={id}
                on={(value) => {
                  identify(value);
                  allow(false);
                }}
              />
            </details>
            <div className="consent">
              <Check
                checked={approved}
                on={allow}
                label="Понимаю, что разговор может записываться, а инструменты агента могут изменять реальные данные."
              />
            </div>
            {!supported && (
              <p role="alert" className="err">
                Для микрофона нужны HTTPS или localhost и поддержка WebRTC.
              </p>
            )}
          </>
        )}
        {error && (
          <p role="alert" className="err">
            {error}
          </p>
        )}
        <div className="row">
          <b className="live-pill">Реальный голосовой тест</b>
          {!active ? (
            <>
              <B disabled={!supported || !approved || !id.trim()} onClick={start}>
                <PhoneCall />
                Начать разговор
              </B>
              <B variant="outline" onClick={onText}>
                Проверить текстом
              </B>
              <Link to="/telephony?tab=3" className="ref">
                Подключения
              </Link>
            </>
          ) : (
            <>
              <span role="status">
                {phase === "connecting"
                  ? "Подключаемся…"
                  : phase === "ending"
                    ? "Завершаем…"
                    : speaking
                      ? "Агент говорит"
                      : muted
                        ? "Микрофон выключен"
                        : "Агент слушает"}
              </span>
              {phase === "live" && (
                <B variant="outline" onClick={toggleMic}>
                  {muted ? "Включить микрофон" : "Выключить микрофон"}
                </B>
              )}
              <B variant="destructive" disabled={phase === "ending"} onClick={stop}>
                <PhoneOff />
                {phase === "connecting" ? "Отменить" : "Завершить разговор"}
              </B>
            </>
          )}
        </div>
        {phase === "ended" && (
          <p role="status">
            Разговор завершён. Запись и результаты обработки зависят от настроек сервера.
          </p>
        )}
        {completedAttempt && (
          <div className="row">
            <Link className="ref" to={"/calls/" + completedAttempt}>
              Открыть карточку разговора и запись в Журнале
            </Link>
          </div>
        )}
        {conversation && <small>ID разговора {conversation}</small>}
        {(phase === "live" || lines.length > 0) && (
          <div className="voice-log stack" role="log" ref={log} aria-label="Реплики разговора">
            {!lines.length && <p>Здесь появятся реплики разговора.</p>}
            {lines.map((line) => (
              <div key={line.key}>
                <b>{line.who}</b>
                <div>{line.text}</div>
              </div>
            ))}
          </div>
        )}
      </article>
      {backendOnline && (
        <details
          onToggle={(e) => setAdvancedOpen((e.currentTarget as HTMLDetailsElement).open)}
        >
          <DisclosureSummary>
            Расширенный стенд (контекст поставщика и быстрые демо-сценарии Контура 2)
          </DisclosureSummary>
          {advancedOpen && (
            <LiveVoiceBench
              campaignId={id.trim() || campaign}
              onCallFinished={() => void refreshWorkspace()}
            />
          )}
        </details>
      )}
    </div>
  );
}
