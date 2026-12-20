import assert from "node:assert/strict";
import { chromium } from "playwright-core";

// Vite dev only. No microphone, external provider or real calls.
const browser = await chromium.launch({ channel: "chrome" });
const p = await browser.newPage();
const base = process.env.BASE_URL || "http://127.0.0.1:5173";
p.setDefaultTimeout(7500);
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
const button = (name) => p.getByRole("button", { name, exact: true });
await p.route("**/api/calls/webrtc-session", (route) =>
  route.fulfill({ json: { conversation_token: "isolated-test" } }),
);
await p.route("**/@elevenlabs_client.js*", (route) =>
  route.fulfill({
    contentType: "application/javascript",
    body: `
    export const VoiceConversation = {
      async startSession(args){
        if(args.connectionType!=="webrtc"||args.conversationToken!=="isolated-test")throw Error()
        window.events.push("start")
        args.onMessage({role:"user",message:"Есть вопрос",event_id:1})
        args.onMessage({role:"agent",message:"Слушаю",event_id:2})
        args.onModeChange({mode:"speaking"})
        return {
          getId:()=>"conv_test",
          setMicMuted:mute=>window.events.push(mute?"mute":"unmute"),
          async endSession(){window.events.push("end");args.onDisconnect({reason:"user"})}
        }
      }
    }
  `,
  }),
);
try {
  await p.goto(base + "/campaigns/k0?test=voice");
  await p.evaluate(() => (window.events = []));
  for (const stop of ["button", "tab"]) {
    await p.getByRole("checkbox").check();
    await button("Начать разговор").click();
    await p.getByText("Агент говорит").waitFor();
    await p.getByRole("log", { name: "Реплики разговора" }).getByText("Есть вопрос").waitFor();
    await p.getByText("Слушаю", { exact: true }).waitFor();
    await button("Выключить микрофон").click();
    await button("Включить микрофон").click();
    if (stop === "button") await button("Завершить разговор").click();
    else await p.getByRole("tab", { name: "Текстовая симуляция" }).click();
  }
  assert.deepEqual(await p.evaluate(() => window.events), [
    "start",
    "mute",
    "unmute",
    "end",
    "start",
    "mute",
    "unmute",
    "end",
  ]);
  assert(
    !(await p.evaluate(() => JSON.stringify([localStorage, sessionStorage]).includes("isolated-test"))),
  );
  assert.deepEqual(errors, []);
  console.log("WebRTC SDK fixture passed for transcript, mute, hangup and leaving the page");
} finally {
  await browser.close();
}
