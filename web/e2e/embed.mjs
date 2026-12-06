// A native app in headless Chromium, for end-to-end tests of the embed page:
// it injects `NapkinHost` the way Android's addJavascriptInterface does, blocks
// every request (the app is offline), hands in a compiled board through
// `napkin.receive` once the page is ready, and records what the page sends.
// usage: node embed.mjs PAGE BOARD_JSON STEPS_JSON [QUERY]
// steps: {"click": sel} {"slider": [block, param, fraction]} {"screenshot": path}
//   {"viewport": [w, h]} the WebView resized · {"receive": true} hand the board in here
//   (default: before the first step) · {"measure": sel} the element's box and its board's
// QUERY: page options, e.g. "?bg=transparent".
// prints {log, snapshot, background, requests, measures, errors} as JSON.
import { createRequire } from 'module';
import { readFileSync } from 'fs';
import { pathToFileURL } from 'url';

const { chromium } = createRequire(import.meta.url)('playwright');
const [, , pagePath, boardPath, stepsJson, query = ''] = process.argv;
const steps = JSON.parse(stepsJson);
const board = readFileSync(boardPath, 'utf8');
const pageUrl = pathToFileURL(pagePath).href + query;

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 760, height: 900 } });
  const errors = [];
  const requests = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route('**/*', (r) => {
    if (r.request().url() === pageUrl) return r.continue();
    requests.push(r.request().url());
    return r.abort();
  });
  await page.addInitScript(() => {
    window.hostLog = [];
    window.NapkinHost = { postMessage: (json) => window.hostLog.push(JSON.parse(json)) };
  });
  await page.goto(pageUrl);
  await page.waitForFunction(() => window.hostLog.some((m) => m.t === 'ready'));
  const receive = async () => {
    await page.evaluate((json) => window.napkin.receive(json), board); // as evaluateJavascript would
    await page.locator('.nk-item').first().waitFor();
  };
  if (!steps.some((step) => step.receive)) await receive();
  const measures = [];
  for (const step of steps) {
    if (step.receive) await receive();
    if (step.viewport) await page.setViewportSize({ width: step.viewport[0], height: step.viewport[1] });
    if (step.measure) {
      measures.push(await page.locator(step.measure).first().evaluate((el) => {
        const box = (r) => ({ x: r.x, y: r.y, w: r.width, h: r.height });
        return { el: box(el.getBoundingClientRect()), board: box(el.closest('.nk-board').getBoundingClientRect()) };
      }));
    }
    if (step.click) await page.locator(step.click).first().click();
    if (step.slider) {
      const [block, param, fraction] = step.slider;
      const input = page.locator(`[data-block="${block}"] .nk-param[data-napkin-id="${param}"] input`);
      await input.evaluate((el, f) => {
        el.value = String(Number(el.min) + f * (Number(el.max) - Number(el.min)));
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
      }, fraction);
    }
    if (step.screenshot) await page.screenshot({ path: step.screenshot, fullPage: true });
    await page.waitForTimeout(100);
  }
  const log = await page.evaluate(() => window.hostLog);
  const snapshot = await page.evaluate(() => window.napkin.snapshot());
  const background = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  console.log(JSON.stringify({ log, snapshot, background, requests, measures, errors }));
} finally {
  await browser.close();
}
