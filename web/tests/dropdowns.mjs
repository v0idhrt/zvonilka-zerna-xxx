import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { choose } from "./select.mjs";

const browser = await chromium.launch({ channel: "chrome" });
const base = process.env.BASE_URL || "http://127.0.0.1:4185";
const p = await browser.newPage();
const errors = [];
p.setDefaultTimeout(7500);
p.on("pageerror", (err) => errors.push(err.message));
const list = p.getByRole("listbox");
const scope = p.locator(".scope [role=combobox]");
const openList = async () => {
  await list.waitFor();
  await p.locator("[role=option]:focus").waitFor();
  const box = await list.boundingBox();
  const { width, height } = p.viewportSize();
  assert(
    box.x >= 10 && box.y >= 10 && box.x + box.width <= width - 10 && box.y + box.height <= height - 10,
    JSON.stringify(box),
  );
  assert(await list.evaluate((el) => el.scrollWidth <= el.clientWidth));
};
try {
  await p.goto(base + "/telephony?campaign=k0");
  await scope.focus();
  await p.keyboard.press("Enter");
  await openList();
  const box = await scope.boundingBox();
  const menu = await list.boundingBox();
  assert(Math.abs(menu.y - box.y - box.height - 7) < 1);
  assert.equal(await list.locator("[data-slot=select-indicator]").count(), 1);
  await p.keyboard.press("ArrowDown");
  await list.getByRole("option", { name: "Подсолнечник 2026" }).and(p.locator(":focus")).waitFor();
  await p.keyboard.press("Enter");
  await p.waitForURL("**/telephony?campaign=k1");
  await p.waitForFunction(() => document.activeElement?.getAttribute("role") === "combobox");
  await choose(scope, "Все кампании");
  assert.equal(new URL(p.url()).searchParams.get("campaign"), "");
  await p.setViewportSize({ width: 1280, height: 425 });
  await p.goto(base + "/campaigns/new?edit=k0&step=6");
  const zone = p.locator('[role=combobox][aria-label="Часовой пояс"]');
  await zone.waitFor();
  await zone.evaluate((el) => el.scrollIntoView({ block: "end" }));
  await zone.click();
  await openList();
  assert.equal(await list.getAttribute("data-side"), "top");
  await p.keyboard.press("End");
  await list.getByRole("option").last().and(p.locator(":focus")).waitFor();
  assert(await list.locator("[data-slot=select-viewport]").evaluate((el) => el.scrollTop > 0));
  await p.keyboard.press("Escape");
  await list.waitFor({ state: "hidden" });
  assert.equal(await zone.innerText(), "Europe/Moscow");
  await p.getByTitle("Светлая тема").click();
  await p.setViewportSize({ width: 320, height: 560 });
  await p.goto(base + "/telephony?campaign=k0");
  await scope.click();
  await openList();
  await p.mouse.click(6, 5);
  await list.waitFor({ state: "hidden" });
  assert.equal(new URL(p.url()).searchParams.get("campaign"), "k0");
  assert.deepEqual(errors, []);
  console.log(
    "Select positioning, keyboard navigation, focus, reset, scrolling and outside click passed",
  );
} finally {
  await browser.close();
}
