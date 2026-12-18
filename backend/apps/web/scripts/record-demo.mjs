// Scripted screen recording of the LedgerGuard demo (ADR-055), for a voiceover.
//
//   cd backend/apps/web
//   node scripts/record-demo.mjs [--out ../../../docs/design-refs/demo-video] [--base http://127.0.0.1:3001]
//
// Needs: the stack, the API with LG_DEMO_TENANT_ID, `./scripts/dev.ps1 demo-merchant`
// running, the dashboard on 3001, and demo-analyst@example.com in e2e/.users.json
// (seed_dashboard_users.py --tenant-demo). Signs in as the demo analyst only, so the video
// never shows another tenant (the IEEE-CIS rows must never appear in a published video).
//
// Output: demo.webm (1920x1080) and scenes.md with each scene's start time, to line the
// narration up in a video editor. Starts the demo traffic, triggers one account-takeover
// attack, opens and declines the resulting case, then stops the traffic.
import { chromium } from 'playwright';
import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const BASE = arg('--base', 'http://127.0.0.1:3001');
const OUT = path.resolve(arg('--out', path.join(here, '../../../../docs/design-refs/demo-video')));
const users = JSON.parse(readFileSync(path.join(here, '../e2e/.users.json'), 'utf8'));
const demo = users.find((u) => u.email === 'demo-analyst@example.com');
if (!demo) throw new Error('demo-analyst@example.com missing: run seed_dashboard_users.py --tenant-demo');

// 1920x1080 at 100 %. Playwright pads, never scales, a video larger than the viewport, so
// the two sizes must match; and CSS zoom would not change the width the layout's
// breakpoints see, so the page is recorded at its real 1080p layout.
const VIEW = { width: 1920, height: 1080 };
const VIDEO = VIEW;

// Playwright videos have no mouse pointer: draw one that follows the real mouse.
const CURSOR = `
  window.addEventListener('DOMContentLoaded', () => {
    const hide = document.createElement('style');
    hide.textContent = 'nextjs-portal { display: none !important; }'; // dev-mode badge
    document.head.appendChild(hide);
    const c = document.createElement('div');
    c.id = '__cursor';
    Object.assign(c.style, { position: 'fixed', zIndex: 2147483647, width: '18px', height: '18px',
      marginLeft: '-9px', marginTop: '-9px', borderRadius: '50%', pointerEvents: 'none',
      background: 'rgba(46,196,182,.35)', border: '2px solid #2ec4b6',
      transition: 'transform .12s ease', left: '-50px', top: '-50px' });
    document.body.appendChild(c);
    document.addEventListener('mousemove', (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; });
    document.addEventListener('mousedown', () => { c.style.transform = 'scale(.7)'; });
    document.addEventListener('mouseup', () => { c.style.transform = 'scale(1)'; });
  });`;

mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch({ headless: false });
const ctx = await browser.newContext({ viewport: VIEW, recordVideo: { dir: OUT, size: VIDEO } });
await ctx.addInitScript(CURSOR);
const page = await ctx.newPage();
const t0 = Date.now();
const scenes = [];
const mark = (title) => {
  const s = Math.round((Date.now() - t0) / 1000);
  scenes.push(`| ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} | ${title} |`);
  console.log(`[${s}s] ${title}`);
};
const hold = (ms) => page.waitForTimeout(ms);

async function moveTo(locator) {
  await locator.scrollIntoViewIfNeeded();
  const box = await locator.boundingBox();
  if (!box) throw new Error('element not visible');
  const target = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  await page.mouse.move(target.x, target.y, { steps: 30 });
  await hold(350);
}
async function click(locator) {
  await moveTo(locator);
  await locator.click();
  await hold(500);
}
async function smoothScroll(px, ms = 2500) {
  const steps = 50;
  for (let i = 0; i < steps; i++) {
    await page.mouse.wheel(0, px / steps);
    await hold(ms / steps);
  }
}

try {
  // 1. Landing page
  mark('Landing page');
  await page.goto(`${BASE}/`);
  await hold(4000);
  await smoothScroll(700, 4000);
  await hold(2500);
  await smoothScroll(-700, 1500);
  await hold(1000);

  // 2. Sign in, start the live traffic
  mark('Sign in as the demo analyst');
  await page.goto(`${BASE}/login`);
  await hold(1200);
  const email = page.getByLabel('Email');
  await click(email);
  await email.pressSequentially(demo.email, { delay: 45 });
  await page.getByLabel('Password').fill(demo.password); // masked on screen
  await click(page.getByRole('button', { name: 'Sign in' }));
  await page.waitForURL(/overview/, { timeout: 30000 });
  // The panel hides itself when a status call fails (e.g. a dropped Redis connection):
  // reload once before giving up.
  if (!(await page.getByTestId('demo-panel').waitFor({ timeout: 15000 }).then(() => true, () => false))) {
    await page.reload();
    await page.getByTestId('demo-panel').waitFor({ timeout: 30000 });
  }
  await hold(1500);
  mark('Overview: start the demo traffic');
  // Always start a fresh run (a fresh 15-minute timer), so it cannot expire mid-take.
  const stop = page.getByTestId('demo-stop');
  if (await stop.isVisible().catch(() => false)) {
    await stop.click();
    await page.getByTestId('demo-start').waitFor({ timeout: 20000 });
  }
  await click(page.getByTestId('demo-start'));
  await page.getByTestId('demo-stop').waitFor({ timeout: 20000 });
  await moveTo(page.getByTestId('demo-panel'));
  await hold(18000);

  // 3. Attack, then watch the queue
  mark('Trigger an account-takeover attack');
  await click(page.getByTestId('demo-attack-account_takeover'));
  await hold(4000);
  mark('Case queue: the attack arrives');
  await click(page.locator('a[href="/cases"]:visible').first());
  await page.waitForURL(/\/cases(\?|$)/);
  const table = page.getByRole('table', { name: /investigation cases/i });
  // The second payment (12,000 USD) is the engine's decline: wait until its summary is in.
  const attackRow = table
    .getByRole('row')
    .filter({ hasText: 'm_ato_' })
    .filter({ hasText: '12,000.00' })
    .filter({ hasText: 'Summarized' })
    .filter({ hasText: /just now|1m ago/ }) // this attack, not an earlier take's
    .first();
  await attackRow.waitFor({ timeout: 90000 });
  await hold(2500);
  await click(attackRow.getByRole('link', { name: /preview/i }).first());
  await hold(7000);

  // 4. The case and its AI summary
  mark('Open the case: AI summary with citations');
  await click(page.getByRole('region', { name: 'Case preview' }).getByRole('link', { name: 'Open case' }));
  await page.waitForURL(/cases\/[0-9a-f-]{36}/);
  await page.getByText(/advisory/i).first().waitFor({ timeout: 60000 });
  await hold(9000);
  const chip = page.locator('a[title^="Go to evidence"]').first();
  if (await chip.count()) {
    mark('Follow a citation to its evidence');
    await click(chip);
    // A document navigation to ?view=evidence: wait for it, not a fixed time.
    await page.waitForURL(/view=evidence/, { timeout: 60000 });
    await page.waitForLoadState('load');
    await hold(6000);
  }

  // 5. Decide
  mark('Analyst declines; the trail records it');
  // The case header (and its Decline button) is on every tab: decide from the evidence.
  await click(page.getByRole('button', { name: 'Decline', exact: true }));
  const dialog = page.getByRole('alertdialog');
  const reason = dialog.getByLabel(/reason/i);
  await click(reason);
  await reason.pressSequentially('Account takeover confirmed: new device, unfamiliar merchant, 12,000 USD.', { delay: 25 });
  await hold(800);
  await click(dialog.getByRole('button', { name: /confirm/i }));
  await page.getByText(/case is closed/i).first().waitFor({ timeout: 15000 });
  await hold(2500);
  await click(page.getByRole('navigation', { name: 'Case views' }).getByRole('link', { name: /^Activity/ }));
  await hold(7000);

  // 6. Scorecard, models
  mark('Scorecard against the ground truth');
  await click(page.locator('a[href="/overview"]:visible').first());
  await page.getByTestId('demo-scorecard').waitFor({ timeout: 20000 });
  await moveTo(page.getByTestId('demo-scorecard'));
  await hold(10000);
  const stopButton = page.getByTestId('demo-stop');
  if (await stopButton.waitFor({ timeout: 10000 }).then(() => true, () => false)) {
    await click(stopButton);
    await hold(1500);
  }
  mark('Models: active model and the shadow challenger');
  await click(page.locator('a[href="/models"]:visible').first());
  await hold(9000);

  // 7. Measured results
  mark('Landing: measured results and the real-data check');
  await page.goto(`${BASE}/#results`);
  await hold(9000);
  await page.goto(`${BASE}/#real-data`);
  await hold(9000);
  mark('End');
} catch (err) {
  console.error('recording stopped:', String(err).slice(0, 300));
  process.exitCode = 1;
} finally {
  const video = page.video();
  await ctx.close();
  await browser.close();
  if (video) renameSync(await video.path(), path.join(OUT, 'demo.webm'));
  writeFileSync(
    path.join(OUT, 'scenes.md'),
    `# Scene start times (demo.webm)\n\n| Time | Scene |\n|---|---|\n${scenes.join('\n')}\n`,
  );
  console.log(`video and scenes.md in ${OUT}`);
}
