// Pass an isolated, blank Playwright browser context. Uses synthetic DOM only.
import assert from "node:assert/strict";
import { measureLayout } from "../../skills/mainframe-frontend/scripts/measure-layout.mjs";

export async function checkLayout(context) {
  const page = await context.newPage();
  try {
    for (const width of [360, 1040]) {
      await page.setViewportSize({ width, height: 520 });
      await page.setContent(`<style>body{margin:0}button{height:40px}
        .local{height:31px} section{width:460px}</style>
        <main><section><button>Save</button><button class="local">private-label</button>
        <input type="hidden" value="private-value"></section></main>`);
      const region = page.locator("main");
      const before = await region.evaluate(measureLayout);
      assert.equal(before.pageOverflow, Math.max(460 - width, 0));
      assert.deepEqual(before.controlHeights.button, [31, 40]);
      assert.doesNotMatch(JSON.stringify(before), /private|Save/);
      await page.addStyleTag({ content: "section{max-width:100%} .local{height:40px}" });
      const after = await region.evaluate(measureLayout);
      assert.equal(after.pageOverflow, 0);
      assert.deepEqual(after.controlHeights.button, [40]);
      assert.equal(after.partial, false);
    }
    await page.setContent("<main>" + "<span></span>".repeat(501) + "</main>");
    assert.equal((await page.locator("main").evaluate(measureLayout)).partial, true);
  } finally {
    await page.close();
  }
}
