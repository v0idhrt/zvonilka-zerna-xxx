import assert from "node:assert/strict";
import { chromium } from "playwright-core";
import { choose } from "./select.mjs";
const browser = await chromium.launch({ channel: "chrome" });
const p = await browser.newPage({ viewport: { width: 1366, height: 840 } });
p.setDefaultTimeout(7500);
const base = process.env.BASE_URL || "http://127.0.0.1:4185";
const go = async (path) => {
  await p.goto(base + path);
  await p.locator("h1").waitFor();
};
const button = (name) => p.getByRole("button", { name, exact: true });
const field = (name) => p.getByLabel(name, { exact: true });
const text = (s) => p.getByText(s, { exact: true }).first();
const calls = [],
  errors = [];
let offline = false,
  failConnect = true;
p.on("pageerror", (e) => errors.push(e.message));
await p.route("**/api/**", (route) => {
  const req = route.request();
  const path = new URL(req.url()).pathname;
  const data = req.postDataJSON();
  calls.push({ path, method: req.method(), data });
  if (offline) return route.fulfill({ status: 503, json: { detail: "unavailable" } });
  switch (path) {
    case "/api/system/credentials":
      return route.fulfill({
        json:
          req.method() === "GET"
            ? {
                voximplant_account_id: 77,
                voximplant_api_key: "DO_NOT_RETURN",
                elevenlabs_api_key: null,
                elevenlabs_tts_speed: 1.02,
                elevenlabs_llm_model: "glm-52",
              }
            : { ok: true },
      });
    case "/api/telephony/connect":
      return route.fulfill({ json: { connected: !failConnect } });
    case "/api/telephony/caller-ids":
      return route.fulfill({
        json: { caller_ids: ["+79991111111", { number: "+79992222222" }, "+79991111111"] },
      });
    case "/api/telephony/voximplant/hangup":
    case "/api/telephony/hangup":
      return route.fulfill({ json: { ok: true } });
    case "/api/calls/webrtc-session":
      return route.fulfill({ json: {} });
    case "/api/campaigns/service-42":
      return route.fulfill({ json: { ok: true } });
    default:
      return route.fulfill({ status: 404, json: {} });
  }
});
try {
  await go("/telephony?tab=3");
  await text("Ключ не настроен").waitFor();
  await button("Настроить").first().click();
  assert.equal(await field("ID аккаунта").inputValue(), "77");
  const key = field("Ключ Platform API");
  assert.equal(await key.inputValue(), "");
  assert.equal(await key.getAttribute("type"), "password");
  await key.fill("FAKE_KEY_123");
  await field("ID приложения").fill("91");
  await field("Номер по умолчанию").fill("888");
  await button("Сохранить на сервере").click();
  await p.getByRole("alert").filter({ hasText: "кодом страны" }).waitFor();
  assert(!calls.some((c) => c.method === "PUT"));
  await field("Номер по умолчанию").fill("+79991111111");
  await button("Сохранить на сервере").click();
  await text("Настройки сохранены на сервере.").waitFor();
  assert.deepEqual(calls.at(-1).data, {
    voximplant_application_id: 91,
    voximplant_caller_id: "+79991111111",
    voximplant_api_key: "FAKE_KEY_123",
  });
  assert.equal(await key.inputValue(), "");
  await button("Закрыть").click();
  await button("Проверить подключение").click();
  await p.getByRole("alert").filter({ hasText: "АТС не подтвердила" }).waitFor();
  failConnect = false;
  await button("Повторить").click();
  await text("+79991111111 +79992222222").waitFor();
  await text("Управление активным звонком").click();
  await button("Завершить звонок АТС").click();
  await field("ID активного звонка на сервере").fill("tel-42");
  assert(!calls.some((c) => c.path.endsWith("hangup")));
  await button("Подтвердить сброс").click();
  await text("Сервер принял запрос на завершение звонка.").waitFor();
  assert.deepEqual(calls.at(-1).data, { call_id: "tel-42" });
  await button("Закрыть").click();
  await p.setViewportSize({ width: 390, height: 850 });
  await button("Настроить").nth(2).click();
  await field("Ключ ElevenLabs").fill("FAKE_VOICE");
  await field("Скорость речи").fill("1.2");
  await button("Сохранить на сервере").click();
  await text("Настройки сохранены на сервере.").waitFor();
  assert.deepEqual(calls.at(-1).data, { elevenlabs_api_key: "FAKE_VOICE", elevenlabs_tts_speed: 1.2 });
  assert(await p.locator('[role="dialog"]').evaluate((el) => el.scrollWidth <= el.clientWidth));
  await button("Закрыть").click();
  await button("Настроить").nth(3).click();
  await field("Публичный HTTPS-адрес бэкенда").fill("https://voice.example.org");
  await button("Сохранить на сервере").click();
  await text("Настройки сохранены на сервере.").waitFor();
  assert.deepEqual(calls.at(-1).data, { public_webhook_base_url: "https://voice.example.org" });
  await button("Закрыть").click();
  await go("/campaigns/new?edit=k0&step=6");
  await choose(field("Источник номеров"), "Voximplant RU");
  await choose(field("Исходящий номер"), "+79992222222");
  await field("Повторы после недозвона").fill("0");
  await field("Сброс при тишине, с").fill("9");
  await field("Вебхук после звонка").fill("http://insecure.example.org");
  await p.getByText(/Для вебхука укажите/).waitFor();
  await field("Вебхук после звонка").fill("https://voice.example.org/callback");
  await field("ID кампании на сервере").fill("service-42");
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const delivery = await p.evaluate(
    () => JSON.parse(localStorage.getItem("agro-demo-v1")).voice.drafts.k0.delivery,
  );
  assert.equal(delivery.max_retries, 0);
  assert.equal(delivery.silence_hangup_seconds, 9);
  assert.equal(delivery.caller_id, "+79992222222");
  assert.equal(delivery.post_call_webhook_url, "https://voice.example.org/callback");
  assert.equal(delivery.provider, "voximplant_ru");
  assert.equal(Object.keys(delivery).length, 10);
  if (process.env.TEST_CAMPAIGN_PATCH) {
    await button("Сохранить параметры на сервере").click();
    await text("Параметры переданы на сервер.").waitFor();
    assert.equal(calls.at(-1).method, "PATCH");
    assert.deepEqual(calls.at(-1).data, { delivery });
  }
  await p.reload();
  await text("Доступно номеров Voximplant 2").waitFor();
  assert.equal(await field("Исходящий номер").innerText(), "+79992222222");
  await go("/campaigns/k0?test=voice");
  assert.equal(await field("ID кампании на сервере").inputValue(), "service-42");
  assert(await button("Начать разговор").isDisabled());
  await p.getByRole("checkbox").check();
  await button("Начать разговор").click();
  await text("Сервер не вернул токен WebRTC.").waitFor();
  assert.deepEqual(calls.at(-1).data, { campaign_id: "service-42" });
  assert(
    !(await p.evaluate(() =>
      /FAKE_KEY|FAKE_VOICE|DO_NOT_RETURN/.test(JSON.stringify([localStorage, sessionStorage])),
    )),
  );
  offline = true;
  await go("/telephony?tab=3");
  await text("Параметры АТС").waitFor();
  assert(await button("Проверить подключение").isDisabled());
  await button("Параметры АТС").first().click();
  assert(await field("Ключ Platform API").isDisabled());
  await button("Закрыть").click();
  offline = false;
  await button("Повторить").click();
  await button("Настроить").first().waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "Settings, key isolation, connection errors, hangup, campaign delivery, WebRTC contract and offline state passed",
  );
} catch (e) {
  console.log(p.url(), errors, (await p.locator("body").innerText()).slice(-400));
  throw e;
} finally {
  await browser.close();
}
