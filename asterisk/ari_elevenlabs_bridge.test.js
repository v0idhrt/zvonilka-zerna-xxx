const test = require("node:test");
const assert = require("node:assert/strict");
const { conversationInit, buildDynamicVariables } = require("./ari_elevenlabs_bridge");

test("start a voice session without an unsupported ElevenLabs source", () => {
  const dynamicVariables = buildDynamicVariables({ to: "889", supplierGreetingTts: "Тест связи" });
  const message = conversationInit({ attemptId: "local-check", dynamicVariables });
  assert.deepEqual(message, {
    type: "conversation_initiation_client_data",
    user_id: "local-check",
    dynamic_variables: dynamicVariables,
  });
  assert.equal(message.dynamic_variables.supplier_greeting_tts, "Тест связи");
});

const {
  decodeAgentAudioForRtp, ulawToPcm16, nextRtpPayload, enqueueOutboundUlaw, clearOutboundQueue,
} = require("./ari_elevenlabs_bridge");

function tone(hz, amplitude = 12000) {
  const pcm = Buffer.alloc(32000);
  for (let i = 0; i < 16000; i++) {
    pcm.writeInt16LE(Math.round(amplitude * Math.sin(2 * Math.PI * hz * i / 16000)), i * 2);
  }
  return pcm;
}

function decode(bytes, state) {
  return decodeAgentAudioForRtp(bytes.toString("base64"), "pcm_16000", state);
}

test("downsampling is independent of odd byte, sample and WS boundaries", () => {
  const pcm = tone(3371);
  const state = {};
  const frames = [];
  for (let i = 0; i < pcm.length; i += 373) frames.push(decode(pcm.subarray(i, i + 373), state));
  assert.equal(Buffer.concat(frames).length, 8000);
  assert.deepEqual(Buffer.concat(frames), decode(pcm));
});

test("telephone band stays clear, ultrasonic aliases and peaks are suppressed", () => {
  const rms = hz => {
    const samples = ulawToPcm16(decode(tone(hz))).subarray(64);
    return Math.sqrt(samples.reduce((sum, x) => sum + x*x, 0) / samples.length);
  };
  assert.ok(Math.abs(rms(1000) / 8485 - 1) < 0.04);
  assert.ok(rms(3200) > 8250);
  assert.ok(rms(5000) < 40);
  assert.ok(Math.max(...ulawToPcm16(decode(tone(1000, 32767)))) < 32124);
});

test("RTP sends 20 ms frames, resets on barge-in and pads short final chunks", () => {
  const s = { sentAgentBytes: 0, underruns: 0 };
  clearOutboundQueue(s);
  enqueueOutboundUlaw(s, Buffer.alloc(160, 1));
  assert.deepEqual(nextRtpPayload(s), Buffer.alloc(160, 255));
  enqueueOutboundUlaw(s, Buffer.alloc(320, 2));
  assert.deepEqual(nextRtpPayload(s), Buffer.alloc(160, 1));
  s.audioState.trailing = Buffer.from([8]);
  clearOutboundQueue(s);
  assert.deepEqual(s.audioState, {});
  enqueueOutboundUlaw(s, Buffer.alloc(15, 3));
  for (let n = 0; n < 2; n++) assert.deepEqual(nextRtpPayload(s), Buffer.alloc(160, 255));
  assert.deepEqual(nextRtpPayload(s), Buffer.concat([Buffer.alloc(15, 3), Buffer.alloc(145, 255)]));
  assert.equal(s.sentAgentBytes, 175);
  assert.equal(s.outboundBytes, 0);
});

test("native ulaw remains byte-exact", () => {
  const bytes = Buffer.from([0, 128, 255, 74]);
  assert.deepEqual(decodeAgentAudioForRtp(bytes.toString("base64"), "ulaw_8000"), bytes);
});

test("pre-answer hangups affect only our outgoing Galaxy channels", () => {
  const { unansweredMobileEvent } = require("./ari_elevenlabs_bridge");
  const channel = { id: "ast-mobile-att1", name: "Mobile/galaxy-1234" };
  for (const [cause, type] of [[17, "busy"], [19, "no_answer"], [21, "rejected"], [16, "no_answer"]]) {
    assert.deepEqual(unansweredMobileEvent({ channel, cause }), { attempt: "att1", type });
  }
  assert.equal(unansweredMobileEvent({ channel: { ...channel, id: "ast-other" } }), null);
  assert.equal(unansweredMobileEvent({ channel: { ...channel, name: "PJSIP/test" } }), null);
});
