/**
 * VoxEngine Scenario: Russian SIP/PSTN <-> ElevenLabs Conversational AI Bridge
 * Platform: Voximplant RU (voximplant.ru)
 *
 * Features:
 * - Native Modules.ElevenLabs full-duplex audio streaming
 * - Sub-500ms barge-in interruption handling via agentsClient.clearMediaBuffer()
 * - Dynamic clientTools forwarding to FastAPI /api/tools/execute (KB search, 1:N upsert, external REST with 409 Conflict)
 * - Configurable silence/answering-machine watchdog timer (default 8s)
 * - Idempotent lifecycle webhook reporting (event_id + attempt_id) to /api/webhooks/voximplant/call-event
 */

require(Modules.ElevenLabs);

let outboundCall = null;
let agentsClient = null;
let silenceTimer = null;
let sessionClosed = false;
let elevenLabsConversationId = null;
let recordingUrl = null;
const transcriptTurns = [];
let callStartedAtMs = Date.now();

function nowOffsetSec() {
  return Math.max(0, Math.round(((Date.now() - callStartedAtMs) / 100) ) / 10);
}

function parseCustomData() {
  const raw = VoxEngine.customData() || "{}";
  try {
    return JSON.parse(raw);
  } catch (err) {
    Logger.write("Failed to parse VoxEngine.customData: " + err);
    return {};
  }
}

async function sendCallEvent(cfg, eventType, extra) {
  if (!cfg.webhook_url || !cfg.attempt_id) {
    return;
  }
  const suffix = (extra && extra.event_suffix) ? ("_" + extra.event_suffix) : "";
  const payload = {
    event_id: "evt_" + cfg.attempt_id + "_" + eventType + suffix,
    attempt_id: cfg.attempt_id,
    campaign_id: cfg.campaign_id || "agro-procurement-default",
    event_type: eventType,
    phone: cfg.to || null,
    elevenlabs_conversation_id: elevenLabsConversationId,
    recording_url: recordingUrl,
    transcript: transcriptTurns,
    metadata: (extra && extra.metadata) || {}
  };

  try {
    await Net.httpRequestAsync(cfg.webhook_url, {
      method: "POST",
      headers: ["Content-Type: application/json"],
      postData: JSON.stringify(payload),
      timeout: 5
    });
  } catch (err) {
    Logger.write("Webhook delivery error (" + eventType + "): " + err);
  }
}

function clearSilenceWatchdog() {
  if (silenceTimer !== null) {
    clearTimeout(silenceTimer);
    silenceTimer = null;
  }
}

function armSilenceWatchdog(cfg) {
  clearSilenceWatchdog();
  const timeoutSec = Number(cfg.silence_hangup_seconds || 8);
  if (timeoutSec <= 0) {
    return;
  }
  silenceTimer = setTimeout(async function () {
    if (sessionClosed) {
      return;
    }
    Logger.write("Silence watchdog triggered after " + timeoutSec + "s; hanging up.");
    await sendCallEvent(cfg, "silence_timeout", {
      metadata: { silence_hangup_seconds: timeoutSec }
    });
    cleanupAndTerminate();
  }, timeoutSec * 1000);
}

function cleanupAndTerminate() {
  if (sessionClosed) {
    return;
  }
  sessionClosed = true;
  clearSilenceWatchdog();
  try {
    if (agentsClient && typeof agentsClient.close === "function") {
      agentsClient.close();
    }
  } catch (e) {
    Logger.write("agentsClient close error: " + e);
  }
  try {
    if (outboundCall) {
      outboundCall.hangup();
    }
  } catch (e) {
    Logger.write("outboundCall hangup error: " + e);
  }
  VoxEngine.terminate();
}

VoxEngine.addEventListener(AppEvents.Started, async function () {
  const cfg = parseCustomData();
  const toNumber = cfg.to;
  const callerId = cfg.caller_id || "+74950000000";
  const agentId = cfg.elevenlabs_agent_id || VoxEngine.getSecretValue("ELEVENLABS_AGENT_ID");
  const xiApiKey = cfg.elevenlabs_api_key || VoxEngine.getSecretValue("ELEVENLABS_API_KEY");

  if (!toNumber || !agentId || !xiApiKey) {
    Logger.write("Missing required call parameters (to / elevenlabs_agent_id / ELEVENLABS_API_KEY)");
    await sendCallEvent(cfg, "failed", {
      metadata: { reason: "missing_parameters" }
    });
    VoxEngine.terminate();
    return;
  }

  // Dial Russian number via external SIP trunk (if sip_uri provided) or Voximplant RU PSTN DID
  if (cfg.sip_uri) {
    outboundCall = VoxEngine.callSIP(cfg.sip_uri, {
      callerid: callerId,
      displayName: cfg.display_name || "Отдел закупок"
    });
  } else {
    outboundCall = VoxEngine.callPSTN(toNumber, callerId);
  }

  outboundCall.addEventListener(CallEvents.Ringing, function () {
    sendCallEvent(cfg, "ringing");
  });

  outboundCall.addEventListener(CallEvents.RecordStarted, function (recEvt) {
    if (recEvt && recEvt.url) {
      recordingUrl = recEvt.url;
    }
  });

  outboundCall.addEventListener(CallEvents.Connected, async function () {
    callStartedAtMs = Date.now();
    outboundCall.record({ hd_audio: true, stereo: true });
    await sendCallEvent(cfg, "answered");

    try {
      agentsClient = await ElevenLabs.createAgentsClient({
        xiApiKey: xiApiKey,
        agentId: agentId,
        dynamicVariables: {
          caller_phone: toNumber || "+79990000000",
          supplier_name: cfg.supplier_name || "сельхозпредприятие",
          supplier_name_tts: cfg.supplier_name_tts || cfg.supplier_name || "сельхозпредприятие",
          supplier_greeting_tts:
            cfg.supplier_greeting_tts ||
            (cfg.supplier_name && cfg.supplier_name !== "сельхозпредприятие"
              ? "Это " + cfg.supplier_name + "?"
              : "Удобно сейчас говорить? Я по закупке зерновых."),
          lead_source: cfg.lead_source || "неизвестен",
          callback_crop: cfg.callback_crop || "",
          callback_crop_spoken: cfg.callback_crop_spoken || "",
          previous_touches_summary: cfg.previous_touches_summary || "первый звонок"
        }
      });

      // Autonomous hangup when ElevenLabs agent invokes built-in `end_call` tool
      const handleAgentClose = async function () {
        if (!sessionClosed) {
          Logger.write("ElevenLabs agent closed session (end_call) -> hanging up PSTN call");
          await sendCallEvent(cfg, "completed", { metadata: { ended_by: "agent_end_call" } });
          cleanupAndTerminate();
        }
      };
      if (ElevenLabs.AgentsEvents.Close) {
        agentsClient.addEventListener(ElevenLabs.AgentsEvents.Close, handleAgentClose);
      }
      if (ElevenLabs.AgentsEvents.Disconnected) {
        agentsClient.addEventListener(ElevenLabs.AgentsEvents.Disconnected, handleAgentClose);
      }

      // Barge-in <= 500ms: immediately flush TTS playback buffer when user interrupts
      agentsClient.addEventListener(ElevenLabs.AgentsEvents.Interruption, function () {
        Logger.write("User barge-in detected -> clearing ElevenLabs media buffer");
        agentsClient.clearMediaBuffer();
        armSilenceWatchdog(cfg);
      });

      // Track user & agent utterances and reset silence timer on user speech
      if (ElevenLabs.AgentsEvents.UserTranscript) {
        agentsClient.addEventListener(ElevenLabs.AgentsEvents.UserTranscript, function (evt) {
          armSilenceWatchdog(cfg);
          const text = (evt && (evt.text || evt.user_transcript || (evt.data && evt.data.user_transcript))) || "";
          if (text) {
            transcriptTurns.push({ role: "user", text: String(text), timestamp_sec: nowOffsetSec() });
          }
        });
      }

      if (ElevenLabs.AgentsEvents.AgentResponse) {
        agentsClient.addEventListener(ElevenLabs.AgentsEvents.AgentResponse, function (evt) {
          armSilenceWatchdog(cfg);
          const text = (evt && (evt.text || evt.agent_response || (evt.data && evt.data.agent_response))) || "";
          if (text) {
            transcriptTurns.push({ role: "agent", text: String(text), timestamp_sec: nowOffsetSec() });
          }
        });
      }

      if (ElevenLabs.AgentsEvents.ConversationInitiationMetadata) {
        agentsClient.addEventListener(ElevenLabs.AgentsEvents.ConversationInitiationMetadata, function (evt) {
          const cid = evt && (evt.conversation_id || (evt.data && evt.data.conversation_id));
          if (cid) {
            elevenLabsConversationId = String(cid);
          }
        });
      }

      // Forward ElevenLabs client tool calls directly to FastAPI /api/tools/execute proxy
      if (ElevenLabs.AgentsEvents.ClientToolCall) {
        agentsClient.addEventListener(ElevenLabs.AgentsEvents.ClientToolCall, async function (evt) {
          clearSilenceWatchdog();
          const toolCall = (evt && (evt.client_tool_call || evt.data || evt)) || {};
          const toolName = toolCall.tool_name || toolCall.name;
          const toolCallId = toolCall.tool_call_id;
          const parameters = toolCall.parameters || {};

          let agentResultText = "Инструмент недоступен.";
          if (cfg.tool_proxy_url && toolName) {
            try {
              const resp = await Net.httpRequestAsync(cfg.tool_proxy_url, {
                method: "POST",
                headers: ["Content-Type: application/json"],
                postData: JSON.stringify({
                  attempt_id: cfg.attempt_id,
                  campaign_id: cfg.campaign_id || "agro-procurement-default",
                  tool_name: toolName,
                  parameters: parameters
                }),
                timeout: 4
              });
              const body = JSON.parse(resp.text || "{}");
              agentResultText = body.agent_text || JSON.stringify(body.result || body);
            } catch (toolErr) {
              Logger.write("Tool proxy call failed: " + toolErr);
              agentResultText = "TIMEOUT: Внешний сервис не ответил за 3 секунды.";
            }
          }

          if (typeof agentsClient.clientToolResult === "function" && toolCallId) {
            agentsClient.clientToolResult({
              tool_call_id: toolCallId,
              result: agentResultText,
              is_error: false
            });
          }
          armSilenceWatchdog(cfg);
        });
      }

      // Full-duplex RTP/WebSocket media bridge between Russian SIP/PSTN call and ElevenLabs ConvAI
      VoxEngine.sendMediaBetween(outboundCall, agentsClient);
      armSilenceWatchdog(cfg);
    } catch (err) {
      Logger.write("ElevenLabs Agents bridge init failed: " + err);
      await sendCallEvent(cfg, "failed", {
        metadata: { reason: "elevenlabs_connect_error", detail: String(err) }
      });
      cleanupAndTerminate();
    }
  });

  outboundCall.addEventListener(CallEvents.Failed, async function (evt) {
    const code = Number((evt && evt.code) || 0);
    let mappedEvent = "failed";
    if (code === 486 || code === 600) {
      mappedEvent = "busy";
    } else if (code === 480 || code === 408) {
      mappedEvent = "no_answer";
    } else if (code === 603) {
      mappedEvent = "rejected";
    }
    await sendCallEvent(cfg, mappedEvent, {
      metadata: { sip_code: code, reason: (evt && evt.reason) || "" }
    });
    cleanupAndTerminate();
  });

  outboundCall.addEventListener(CallEvents.Disconnected, async function () {
    if (!sessionClosed) {
      await sendCallEvent(cfg, "completed");
      cleanupAndTerminate();
    }
  });
});
