/* Load pages at phone width. Report script errors and sideways overflow.
 *
 *   NODE_PATH="$(npm root -g)" node page-check.cjs <origin> <page> [page...]
 *
 * Exits 1 if any page fails. Failed network requests (crests, live feeds)
 * are ignored, because a local server cannot answer them.
 */
const { chromium } = require('playwright');
const { existsSync } = require('node:fs');

const [origin, ...pages] = process.argv.slice(2);
if (!origin || !pages.length) {
  console.error('usage: page-check.cjs <origin> <page> [page...]');
  process.exit(1);
}
const chrome = [process.env.CHROMIUM, '/usr/bin/google-chrome', '/usr/bin/chromium']
  .find((p) => p && existsSync(p));

(async () => {
  const browser = await chromium.launch(chrome ? { executablePath: chrome } : {});
  let failed = 0;
  for (const page of pages) {
    const tab = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    tab.on('pageerror', (e) => errors.push(e.message));
    const res = await tab.goto(`${origin}/${page}`, { waitUntil: 'load', timeout: 60000 });
    if (!res || !res.ok()) errors.push(`HTTP ${res ? res.status() : 'no answer'}`);
    await tab.waitForTimeout(3000);
    const { over, text } = await tab.evaluate(() => ({
      over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      text: document.body.innerText.trim().length
    }));
    if (over > 1) errors.push(`${over}px wider than the screen`);
    if (text < 200) errors.push(`almost empty: ${text} characters`);
    console.log(`${errors.length ? 'FAIL' : 'ok  '} ${page}${errors.length ? ': ' + errors.join(' | ') : ''}`);
    if (errors.length) failed++;
    await tab.close();
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e.message); process.exit(1); });
