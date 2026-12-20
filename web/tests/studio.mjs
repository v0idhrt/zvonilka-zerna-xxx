import { choose } from './select.mjs'
import { chromium } from "playwright-core";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ viewport: { width: 1280, height: 840 }, reducedMotion: "reduce" });
page.setDefaultTimeout(5500);
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const go = async (path) => {
  await page.goto((process.env.BASE_URL || "http://127.0.0.1:4185") + path);
  await page.locator("h1").waitFor();
  await page.evaluate(() => document.fonts.ready);
};
const button = (name) => page.getByRole("button", { name, exact: true });
async function fits() {
  const widths = await page
    .locator(".campaign-list .gridbox")
    .evaluate((el) => [el.clientWidth, el.querySelector("table").clientWidth]);
  assert(widths[1] <= widths[0] + 1, JSON.stringify(widths));
}
try {
  await go("/campaigns");
  assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
  const pause = button("Приостановить симуляцию");
  await pause.hover();
  await page.getByRole("tooltip").waitFor();
  const width = (await pause.boundingBox()).width;
  await pause.click();
  assert.equal((await button("Возобновить симуляцию").boundingBox()).width, width);
  assert(await page.locator(".tile-ratio").first().evaluate(el => parseFloat(getComputedStyle(el).fontSize) >= 13));
  const rows = page.locator("tbody tr");
  const count = await rows.count();
  const active = page.locator(".status-tile").filter({ hasText: "Активные" });
  const total = Number(await active.locator("strong").innerText());
  assert(total > 0 && total < count);
  await active.focus();
  await page.keyboard.press("Enter");
  assert.equal(await rows.count(), total);
  assert.equal(await active.getAttribute("aria-pressed"), "true");
  await active.click();
  assert.equal(await rows.count(), count);
  await page.locator(".filter-toggle").click();
  await choose(page.getByLabel("Статус", { exact: true }), "На паузе");
  assert.equal(await page.locator(".status-tile[aria-pressed=true] .tile-band").innerText(), "На паузе");
  await button("Сбросить фильтры").click();
  assert.equal(await rows.count(), count);
  await page.locator(".filter-toggle").click();
  await fits();
  await button("Развернуть меню").click();
  await page.getByText("Телефония и очередь", { exact: true }).waitFor();
  await fits();
  await button("Свернуть меню").click();
  for (const width of [1440, 1024, 390, 320]) {
    await page.setViewportSize({ width, height: 820 });
    await page.locator(width <= 960 ? "table.folded" : "table:not(.folded)").waitFor();
    await fits();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  await button("Меню").click();
  assert.equal(await page.locator("[data-sidebar=menu-button]").count(), 4);
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  await button("Светлая тема").click();
  await go("/campaigns");
  assert.equal(await page.locator("html").getAttribute("data-theme"), "light");
  await button("Тёмная тема").click();
  await button("Быстрый переход").click();
  await page.getByLabel("Найти кампанию или агента").fill("Закупка пшеницы");
  await page.getByRole("dialog").getByRole("link").first().click();
  await page.waitForURL("**/campaigns/k0");
  await page.locator(".call-donut").waitFor();
  assert.equal(await page.locator(".call-day").count(), 7);
  const mix = await page.locator(".call-mix dd").allInnerTexts();
  assert.equal(
    mix.reduce((sum, n) => sum + Number(n), 0),
    Number(await page.locator(".call-donut strong").innerText()),
  );
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.locator(".metric-card a").filter({ hasText: "Перезвоны" }).click();
  await page.waitForURL("**/telephony?campaign=k0&tab=1");
  await go("/campaigns/k6");
  await page.getByText("Пока нет завершённых звонков").waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "Status filters, desktop and mobile layouts, navigation, themes, campaign charts and empty state passed",
  );
} finally {
  await browser.close();
}
