import assert from "node:assert/strict";
import { chromium } from "playwright-core";
import { choose } from "./select.mjs";

const browser = await chromium.launch({ channel: "chrome" });
const p = await browser.newPage();
const base = process.env.BASE_URL || "http://127.0.0.1:5173";
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
p.setDefaultTimeout(7000);
const button = (name) => p.getByRole("button", { name, exact: true });
const go = async (path) => {
  await p.goto(base + "/" + path);
  await p.locator("h1").waitFor();
  await p.evaluate(() => document.fonts.ready);
};
try {
  await go("agents");
  const portraits = await p.locator(".agents img").evaluateAll((els) => els.map((el) => el.src));
  assert.equal(new Set(portraits).size, 5);
  await go("campaigns/new");
  assert.equal(await p.locator("[data-invalid=true]").count(), 0);
  await button("Продолжить").click();
  await p.locator("[data-invalid=true] button").waitFor();
  assert.equal(await p.locator("[data-invalid=true]").count(), 1);
  await go("campaigns/new?edit=k0&step=4");
  const first = p.locator(".stage-line textarea").first();
  const initial = await first.inputValue();
  await button("Опустить этап").first().click();
  assert.notEqual(await first.inputValue(), initial);
  await button("Поднять этап").nth(1).click();
  assert.equal(await first.inputValue(), initial);
  await go("campaigns/new?edit=k0&step=6");
  assert.equal(await p.getByText(/Номера Voximplant недоступны/).count(), 0);
  await go("campaigns/k0?test=voice");
  await p.getByRole("checkbox").check();
  await choose(p.getByRole("combobox", { name: "Кампания" }), "Подсолнечник 2026");
  await p.waitForURL("**/campaigns/k1?test=voice");
  await p.getByRole("heading", { name: "Подсолнечник 2026" }).waitFor();
  assert(await button("Начать разговор").isDisabled());
  await go("results?campaign=k0");
  async function checkLaneScroll() {
    const lane = p.locator(".lanes section").filter({ has: p.locator(".lane-contact:nth-child(10)") }).first();
    assert(await p.evaluate(() => document.documentElement.scrollHeight <= innerHeight));
    const heights = await p.locator(".lanes h3").evaluateAll(headers => headers.map(h => h.clientHeight));
    assert.equal(new Set(heights).size, 1);
    const items = lane.locator(".lane-items");
    await items.scrollIntoViewIfNeeded();
    const header = lane.locator("h3");
    const top = (await header.boundingBox()).y;
    await items.evaluate(el => { el.scrollTop = el.scrollHeight });
    assert(await items.evaluate(el => el.scrollTop > 0));
    assert(Math.abs((await header.boundingBox()).y - top) < 1);
    const last = await lane.locator(".lane-contact").last().boundingBox();
    const bounds = await lane.boundingBox();
    assert(last.y + last.height <= bounds.y + bounds.height - 5);
    assert(last.y >= top + (await header.boundingBox()).height);
    assert(await p.locator(".lanes").evaluate(el => el.scrollHeight <= el.clientHeight + 1));
  }
  async function checkListHeader() {
    const lane = p.locator(".lane-list section:has(.lane-contact:nth-child(10))").first();
    await lane.locator(".lane-contact").nth(4).evaluate(el => el.scrollIntoView());
    const top = await p.locator(".top").evaluate(el => Math.max(0, el.getBoundingClientRect().bottom));
    const header = lane.locator("h3");
    assert(Math.abs((await header.boundingBox()).y - top) < 1);
    assert(await header.evaluate(el => getComputedStyle(el).backgroundColor.startsWith("rgb(")));
  }
  await p.setViewportSize({width: 1800, height: 900});
  await button("Этапы влево").waitFor({state:"hidden"});
  await p.setViewportSize({width: 1366, height: 700});
  await button("Этапы вправо").waitFor();
  assert(await button("Этапы влево").isDisabled());
  await button("Этапы вправо").click();
  await p.locator('button[aria-label="Этапы влево"]:enabled').waitFor();
  await button("Этапы влево").click();
  await p.locator('button[aria-label="Этапы влево"]:disabled').waitFor();
  await checkLaneScroll();
  await p.getByRole("tab", { name: "Список" }).click();
  await checkListHeader();
  for (const width of [390, 320]) {
    await p.setViewportSize({ width, height: 844 });
    await go("campaigns");
    await button("Показать").click();
    await p.locator(".status-tile").first().waitFor();
    await button("Свернуть").click();
    await p.locator(".folded .fold-note").first().waitFor();
    await go("campaigns/new");
    await choose(p.getByLabel("Шаг настройки"), 4);
    await p.locator(".stage-editor").first().waitFor();
    await go("telephony?tab=1");
    await p.locator(".fold-note").filter({ hasText: "Перезвон " }).first().waitFor();
    await go("calls");
    assert.deepEqual((await p.locator("th").allTextContents()).slice(0, 2), ["Контакт", "Соединение"]);
    await go("results?campaign=k0");
    await p.locator(".lane-list").waitFor();
    await checkListHeader();
    await choose(p.getByLabel("Этап воронки"), 1);
    assert.equal(await p.locator(".lane-list section").count(), 1);
    await p.getByRole("tab", { name: "Доска" }).click();
    await p.locator(".lanes").waitFor();
    await checkLaneScroll();
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  assert.deepEqual(errors, []);
  console.log("Audit controls, consent reset, stages, mobile callbacks and journal passed");
} finally {
  await browser.close();
}
