// A minimal MCP Apps host in headless Chromium, for end-to-end tests of the
// inline view: it loads the app page in a cross-origin iframe, answers
// ui/initialize, sends the tool result, and records what the app sends back.
// usage: node mcpapp.mjs DIR STEPS_JSON
//   DIR holds view.html (the ui:// resource), result.json (the tool result)
//   and fonts/ (what the app's CSS points to, at http://napkin.test/fonts/).
// steps: {"click": sel} {"ask": text} {"pause": ms} {"screenshot": path}
// prints the host's log (every message from the app) as JSON.
import { createRequire } from 'module';
import { readFileSync } from 'fs';
import { join } from 'path';

const { chromium } = createRequire(import.meta.url)('playwright');
const [, , dir, stepsJson] = process.argv;
const steps = JSON.parse(stepsJson);
const result = readFileSync(join(dir, 'result.json'), 'utf8');

const HOST = `<!doctype html><html><body style="margin:0;background:#f4f4f5">
<iframe id="app" src="http://app.test/view.html" style="width:720px;height:200px;border:0;background:#fff"></iframe>
<script>
const log = (window.hostLog = []);
const frame = document.getElementById('app');
const reply = (id, result) => frame.contentWindow.postMessage({ jsonrpc: '2.0', id, result }, '*');
window.addEventListener('message', (e) => {
  if (e.source !== frame.contentWindow) return;
  const m = e.data;
  log.push(m);
  if (m.method === 'ui/initialize') {
    reply(m.id, { protocolVersion: '2026-01-26', hostInfo: { name: 'test-host', version: '1' },
      hostCapabilities: { serverTools: {}, openLinks: {}, updateModelContext: { text: {} }, message: { text: {} } },
      hostContext: { theme: 'light', displayMode: 'inline' } });
  } else if (m.method === 'ui/notifications/initialized') {
    frame.contentWindow.postMessage({ jsonrpc: '2.0', method: 'ui/notifications/tool-input', params: { arguments: {} } }, '*');
    frame.contentWindow.postMessage({ jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: ${result} }, '*');
  } else if (m.method === 'ui/notifications/size-changed') {
    frame.style.height = m.params.height + 'px';
  } else if (m.id !== undefined && m.method) {
    reply(m.id, m.method === 'tools/call' ? { content: [{ type: 'text', text: 'ok' }] } : {});
  }
});
</script></body></html>`;

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 760, height: 900 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route('http://host.test/**', (r) => r.fulfill({ contentType: 'text/html', body: HOST }));
  await page.route('http://app.test/view.html', (r) => r.fulfill({ contentType: 'text/html', path: join(dir, 'view.html') }));
  await page.route('http://napkin.test/fonts/*', (r) =>
    r.fulfill({ contentType: 'font/woff2', path: join(dir, 'fonts', r.request().url().split('/').pop()) }));
  await page.goto('http://host.test/');
  const app = page.frameLocator('#app');
  await app.locator('.nk-item').first().waitFor();
  for (const step of steps) {
    if (step.click) await app.locator(step.click).first().click();
    if (step.ask) {
      await app.locator('.nk-app-ask input').fill(step.ask);
      await app.locator('.nk-app-ask button[type=submit]').click();
    }
    if (step.pause) await page.waitForTimeout(step.pause);
    if (step.screenshot) await page.screenshot({ path: step.screenshot, fullPage: true });
    await page.waitForTimeout(100);
  }
  const log = await page.evaluate(() => window.hostLog);
  console.log(JSON.stringify({ log, errors }));
} finally {
  await browser.close();
}
