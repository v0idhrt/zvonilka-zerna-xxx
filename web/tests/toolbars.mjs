import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const browser = await chromium.launch({ channel: "chrome", ignoreDefaultArgs: ["--hide-scrollbars"] });
const page = await browser.newPage();
page.setDefaultTimeout(7500);
const base = process.env.BASE_URL || "http://127.0.0.1:4185";
try {
  for (const width of [1366, 390, 320]) {
    await page.setViewportSize({ width, height: 840 });
    for (const path of ["calls", "campaigns", "contacts/base", "telephony?tab=2",
      "results?campaign=k0&tab=1", "results?campaign=k0&tab=3"]) {
      await page.goto(base + "/" + path);
      const bar = page.locator(".grid-tools, .base-tools").first();
      await bar.waitFor();
      await page.evaluate(() => document.fonts.ready);
      const positions = () => bar.evaluate(el => {
        const controls = el.querySelectorAll("button, a, .upload, .base-create input");
        return Array.from(controls, c => {
          const {x,y,width,height} = c.getBoundingClientRect();
          return [x, y + height / 2, width];
        });
      });
      const before = await positions();
      const context = path + " at " + width;
      assert(before.every(pos => Math.abs(pos[1] - before[0][1]) < 1), context);
      assert(await bar.evaluate(el => el.scrollWidth <= el.clientWidth + 1), context);
      const filters = bar.locator(".filter-toggle");
      if (await filters.count()) {
        for (const expanded of ["true", "false"]) {
          await filters.click();
          assert.equal(await filters.getAttribute("aria-expanded"), expanded);
          assert.deepEqual(await positions(), before, context);
        }
      }
    }
  }
  console.log("Toolbar alignment and filter positions passed at 1366, 390 and 320 px");
} finally {
  await browser.close();
}
