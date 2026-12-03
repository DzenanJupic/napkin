// Drive a viewer in headless Chromium, for end-to-end tests.
// usage: node drive.mjs URL STEPS_JSON
// steps: {"wait": sel} {"click": sel} {"ask": text} {"slider": [block, param, fraction]}
//        {"pause": ms} {"screenshot": path}
// A click with "force": true skips Playwright's check that the element itself is on
// top: the mouse still clicks its centre, so whatever is hit there gets the click.
import { createRequire } from 'module';

const { chromium } = createRequire(import.meta.url)('playwright'); // CJS lookup honours NODE_PATH
const [, , url, stepsJson] = process.argv;
const steps = JSON.parse(stepsJson);

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1000, height: 900 } });
  page.on('pageerror', (e) => console.error('pageerror:', e.message));
  await page.goto(url);
  await page.waitForSelector('.status[data-state="open"]');
  for (const step of steps) {
    if (step.wait) await page.waitForSelector(step.wait);
    if (step.click) await page.click(step.click, { force: Boolean(step.force) });
    if (step.ask) {
      await page.fill('#question', step.ask);
      await page.click('#ask button');
    }
    if (step.slider) {
      const [block, param, fraction] = step.slider;
      const input = page.locator(`[data-block="${block}"] .nk-param[data-napkin-id="${param}"] input`);
      await input.evaluate((el, f) => {
        const r = el;
        r.value = String(Number(r.min) + f * (Number(r.max) - Number(r.min)));
        r.dispatchEvent(new Event('input', { bubbles: true }));
        r.dispatchEvent(new Event('change', { bubbles: true }));
      }, fraction);
    }
    if (step.pause) await page.waitForTimeout(step.pause);
    if (step.screenshot) await page.screenshot({ path: step.screenshot, fullPage: true });
    await page.waitForTimeout(150); // let the WebSocket deliver
  }
} finally {
  await browser.close();
}
