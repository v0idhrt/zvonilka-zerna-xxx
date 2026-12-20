import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ reducedMotion: "reduce" });
const base = process.env.BASE_URL || "http://127.0.0.1:4185";
const errors = [];
page.setDefaultTimeout(9000);
page.on("pageerror", e => errors.push(e.message));

async function go(path) {
  await page.goto(base + path);
  await page.locator("h1").waitFor();
}
const button = name => page.getByRole("button", { name, exact: true });
const hasOpenParent = trigger => trigger.evaluate(el => el.parentElement.open);

try {
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await go("/campaigns/new?edit=k0&step=3");
    if (width === 390) await button("Светлая тема").click();
    const item = page.locator("summary").filter({hasText: "Предприятие"}).first();
    const chevron = item.locator('svg[data-icon="hugeicons"]');
    await chevron.waitFor();
    assert.equal(await item.evaluate(el => getComputedStyle(el).listStyleType), "none");
    const initial = await chevron.evaluate(el => getComputedStyle(el).transform);
    await item.press("Enter");
    assert(await hasOpenParent(item));
    await page.waitForFunction(([svg, before]) => getComputedStyle(svg).transform !== before,
      [await chevron.elementHandle(), initial]);
    const nested = page.locator("summary:visible").filter({hasText: "Идентификатор поля"}).first();
    await nested.click();
    assert(await hasOpenParent(nested));
    assert(await hasOpenParent(item));
    await item.press("Space");
    assert(!(await hasOpenParent(item)));
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await go("/campaigns");
  assert.equal(await page.locator('[data-sidebar="menu-button"] svg[data-icon="hugeicons"]').count(), 4);
  const header = page.locator("th[tabindex]").first();
  await header.press("Enter");
  await header.locator('svg[data-icon="hugeicons"]').waitFor();
  await go("/campaigns/new?edit=k0&step=2");
  await page.getByRole("tab", {name: "Граф"}).click();
  const controls = page.locator(".react-flow__controls");
  await controls.waitFor();
  assert.equal(await controls.locator('button svg[data-icon="hugeicons"]').count(), 4);
  await button("Заблокировать граф").click();
  await button("Разблокировать граф").click();
  await button("Увеличить").click();
  await button("Показать весь граф").click();
  assert.deepEqual(errors, []);
  console.log("Hugeicons navigation, sorting, nested disclosures, keyboard and graph controls passed");
} finally {
  await browser.close();
}
