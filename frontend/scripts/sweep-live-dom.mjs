/**
 * The live-DOM sweep: horizontal overflow, the SC 2.5.8 target-size floor, and axe's
 * `color-contrast`, measured in a real browser at every width × appearance × density.
 *
 * jsdom has no layout, so `a11y.test.tsx` cannot see a box's size or whether a page
 * scrolls sideways. Until this file those two checks were run by hand in a browser, which
 * meant they covered whichever screens someone thought to open — and `/_styleguide`, where
 * primitives exist before any screen uses them, was never one (see PROJECT-LOG.md, open
 * item "Gates cover screens"). The 2026-09-27 run of an ad hoc version found the label
 * chip 22px tall on every screen that showed one.
 *
 * Needs the dev stack running (`scripts/dev.ps1`, or the API on :8000 and `npm run dev`).
 * Public surfaces and the styleguide are always swept. Signed-in screens are swept when
 * `RECON_SWEEP_EMAIL` and `RECON_SWEEP_PASSWORD` name a confirmed account with at least
 * one project and one target. `RECON_SWEEP_SCANS` (`outcome:id,…`, printed by
 * `sweep-seed.mjs`) adds the detail page of each scan named.
 *
 *   npm run sweep
 *   RECON_SWEEP_URL=http://localhost:5174 npm run sweep
 *   RECON_SWEEP_CHROMIUM=/path/to/chrome npm run sweep
 *
 * `playwright-core` ships no browser. By default this drives the installed Chrome
 * (`channel: 'chrome'`); `RECON_SWEEP_CHROMIUM` points it at any other Chromium build.
 * Exits 1 on any finding, so it can gate once something runs it.
 */
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

import { chromium } from 'playwright-core';

import { totp } from './sweep-totp.mjs';

const BASE = process.env.RECON_SWEEP_URL ?? 'http://localhost:5173';
const EMAIL = process.env.RECON_SWEEP_EMAIL;
const PASSWORD = process.env.RECON_SWEEP_PASSWORD;
const SCANS = (process.env.RECON_SWEEP_SCANS ?? '')
  .split(',')
  .filter(Boolean)
  .map((entry) => entry.split(':'));
const MFA_EMAIL = process.env.RECON_SWEEP_MFA_EMAIL;
const MFA_SECRET = process.env.RECON_SWEEP_MFA_SECRET;
const WIDTHS = [1280, 390, 375];
const APPEARANCES = ['light', 'dark'];
const DENSITIES = ['comfortable', 'compact'];
/** SC 2.5.8 (Target Size, Minimum), in CSS pixels. */
const FLOOR = 24;

const require = createRequire(import.meta.url);
const AXE = readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8');

const settle = async (page) => {
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(250);
};

/** Surfaces reachable without a session. */
const publicStates = {
  'sign-in': async (page) => {
    await page.goto(`${BASE}/sign-in`);
    await settle(page);
  },
  register: async (page) => {
    await page.goto(`${BASE}/register`);
    await settle(page);
  },
  styleguide: async (page) => {
    await page.goto(`${BASE}/_styleguide`);
    await settle(page);
  },
};

/**
 * How a surface is switched between appearances and densities. The app's screens follow the
 * root attributes `preferences.ts` writes, so setting those is what the product does. The
 * styleguide does not: it keeps both in React state, writes the attributes *from* that state,
 * and computes its accent candidates from it — setting the attribute behind its back renders
 * a light-appearance hex on dark tokens, a combination no reviewer can reach, and reports it
 * as a contrast failure. There the sweep uses the page's own radios.
 */
const switchers = {
  styleguide: async (page, appearance, density) => {
    await page.getByRole('group', { name: 'Appearance' }).getByRole('radio', { name: appearance, exact: true }).check();
    await page.getByRole('group', { name: 'Density' }).getByRole('radio', { name: density, exact: true }).check();
  },
};

/**
 * Wait until switching appearance or density has finished painting.
 *
 * A fixed 150 ms sleep used to stand here, and fields cross-fade their background over
 * `--motion-fast` (120 ms). CI run 39504045479 measured the register form mid-fade, dark text
 * on the light background (1.29:1), on one of 168 checks: a transition only starts at the next
 * style recalculation, which a slow runner can push past the margin. Two animation frames make
 * the new styles apply and their transitions exist; then every running animation is awaited,
 * capped so a looping one cannot hang the sweep.
 */
async function settleAnimations(page) {
  await page.evaluate(async () => {
    const frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));
    await frame();
    await frame();
    const running = document.getAnimations().map((a) => a.finished.catch(() => undefined));
    await Promise.race([Promise.all(running), new Promise((resolve) => setTimeout(resolve, 2000))]);
  });
}

async function setRootAttributes(page, appearance, density) {
  await page.evaluate(
    ([a, d]) => {
      document.documentElement.setAttribute('data-appearance', a);
      document.documentElement.setAttribute('data-density', d);
    },
    [appearance, density],
  );
}

async function openTargets(page) {
  await page.goto(`${BASE}/projects`);
  await settle(page);
  await page.getByRole('button', { name: /^Add target$/ }).first().click();
  await settle(page);
}

async function openFirstTarget(page) {
  await openTargets(page);
  // The targets table by its caption — the projects table above it has rows too. Rows,
  // not text: a cell holds the value and a kind note, so no exact text match exists.
  await page.getByRole('table', { name: /^Targets in/ }).getByRole('row').nth(1).click();
  await settle(page);
}

/** Spec 003 and 004 surfaces, reached the way a user reaches them. */
const signedInStates = {
  // Also the project's scan history (Spec 004), which renders under the target list.
  'target list + add': openTargets,
  'add target (range)': async (page) => {
    await openTargets(page);
    await page.getByRole('radio', { name: /^range/i }).first().check();
    await settle(page);
  },
  'target detail': openFirstTarget,
  'delete dialog': async (page) => {
    await openFirstTarget(page);
    await page.getByRole('button', { name: /^Delete permanently$/ }).first().click();
    await settle(page);
  },
  'grants list': async (page) => {
    await page.goto(`${BASE}/grants`);
    await settle(page);
  },
  // Spec 004 (T091). The dashboard's scan panel, with the seeded Blocked and Failed counted
  // apart, and a target whose own history holds a scan.
  dashboard: async (page) => {
    await page.goto(`${BASE}/`);
    await settle(page);
  },
  'target scan history': async (page) => {
    await openTargets(page);
    await page
      .getByRole('table', { name: /^Targets in/ })
      .getByRole('row', { name: /denied\.sweep-fixture-example\.com/ })
      .click();
    await settle(page);
  },
  ...Object.fromEntries(
    SCANS.map(([outcome, id]) => [
      `scan detail (${outcome})`,
      async (page) => {
        await page.goto(`${BASE}/scans?id=${id}`);
        await settle(page);
      },
    ]),
  ),
};

/**
 * Spec 005 T059 — what an enrolled user sees: the second step (reached by the password), the
 * recovery explanation, the cancel link's answer, and Security with its factor. Reached as
 * the seed's second account, whose authenticator secret the seed printed.
 */
const secondFactorStates = {
  'second-step': async (page) => {
    await page.goto(`${BASE}/sign-in`);
    await page.getByLabel(/email/i).fill(MFA_EMAIL);
    await page.getByLabel(/password/i).fill(PASSWORD);
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL((url) => url.pathname === '/sign-in/second-factor');
    await settle(page);
  },
  'start-recovery': async (page) => {
    await page.getByRole('link', { name: "I've lost my factor and my recovery codes" }).click();
    await page.waitForURL((url) => url.pathname === '/sign-in/recover');
    await settle(page);
  },
  'cancel-recovery': async (page) => {
    await page.goto(`${BASE}/recovery/cancel`);
    await settle(page);
  },
  security: async (page) => {
    await page.goto(`${BASE}/sign-in`);
    await page.getByLabel(/email/i).fill(MFA_EMAIL);
    await page.getByLabel(/password/i).fill(PASSWORD);
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL((url) => url.pathname === '/sign-in/second-factor');
    await page.getByLabel('Authentication code').fill(totp(MFA_SECRET, 1));
    await page.getByRole('button', { name: 'Verify' }).click();
    await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
    await page.goto(`${BASE}/settings/security`);
    await settle(page);
  },
};

async function signIn(page) {
  await page.goto(`${BASE}/sign-in`);
  await page.getByLabel(/email/i).fill(EMAIL);
  await page.getByLabel(/password/i).fill(PASSWORD);
  await page.getByRole('button', { name: /sign in/i }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
  await settle(page);
}

/** Runs in the page. Kept self-contained: it is serialized, not closed over. */
async function measure({ axeSource, floor }) {
  const found = { overflow: null, small: [], contrast: [], undecided: 0 };
  const root = document.documentElement;
  if (root.scrollWidth > root.clientWidth + 1) {
    const wide = [...document.querySelectorAll('body *')]
      .filter((el) => el.getBoundingClientRect().right > root.clientWidth + 1)
      .slice(-3)
      .map((el) => `${el.tagName.toLowerCase()} "${(el.textContent ?? '').trim().slice(0, 40)}"`);
    found.overflow = `${root.scrollWidth}px > ${root.clientWidth}px: ${wide.join(' | ')}`;
  }
  const controls = 'button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button]';
  for (const el of document.querySelectorAll(controls)) {
    let box = el.getBoundingClientRect();
    // A radio or checkbox is operated through its label, which is the target that counts.
    if (el.matches('input[type=radio], input[type=checkbox]')) {
      const label = el.closest('label') ?? (el.id ? document.querySelector(`label[for="${el.id}"]`) : null);
      if (label) box = label.getBoundingClientRect();
    } else if (getComputedStyle(el).visibility === 'hidden') {
      continue;
    }
    if (box.width === 0 && box.height === 0) continue;
    // SC 2.5.8's inline exception: a link inside a sentence.
    if (el.tagName === 'A' && el.closest('p, li') && getComputedStyle(el).display === 'inline') continue;
    if (box.width < floor || box.height < floor) {
      const name = (el.getAttribute('aria-label') ?? el.textContent ?? '').trim().slice(0, 40);
      found.small.push(`${el.tagName.toLowerCase()} "${name}" ${box.width.toFixed(0)}×${box.height.toFixed(0)}`);
    }
  }
  if (!window.axe) window.eval(axeSource);
  // Rejected accent candidates on the styleguide fail contrast by design: each renders the
  // accent as it would ship, beside the measurement that disqualified it. The chosen one is
  // still checked, which is the one that ships.
  const context = { include: [document], exclude: [['[data-candidate]:not([data-chosen])']] };
  const result = await window.axe.run(context, { runOnly: ['color-contrast'] });
  for (const violation of result.violations) {
    for (const node of violation.nodes) found.contrast.push(`${node.target.join(' ')}: ${node.failureSummary ?? ''}`.slice(0, 200));
  }
  found.undecided = result.incomplete.reduce((sum, item) => sum + item.nodes.length, 0);
  return found;
}

async function sweep(page, states) {
  const findings = [];
  let checks = 0;
  for (const [name, reach] of Object.entries(states)) {
    await page.setViewportSize({ width: 1280, height: 900 });
    await reach(page);
    for (const width of WIDTHS) {
      for (const appearance of APPEARANCES) {
        for (const density of DENSITIES) {
          await page.setViewportSize({ width, height: 900 });
          // One reach serves twelve checks; see `switchers` for why the method varies.
          await (switchers[name] ?? setRootAttributes)(page, appearance, density);
          await settleAnimations(page);
          const where = `${name} @${width} ${appearance}/${density}`;
          const found = await page.evaluate(measure, { axeSource: AXE, floor: FLOOR });
          checks += 1;
          if (found.overflow) findings.push(`OVERFLOW  ${where}: ${found.overflow}`);
          for (const s of found.small) findings.push(`TARGET    ${where}: ${s}`);
          for (const s of found.contrast) findings.push(`CONTRAST  ${where}: ${s}`);
          // Not a failure: axe could not resolve the background (a scrim, an overlap).
          // Reported so a person checks those nodes by hand rather than trusting a pass.
          if (found.undecided) console.log(`note      ${where}: ${found.undecided} node(s) axe could not decide`);
        }
      }
    }
  }
  return { findings, checks };
}

const browser = await chromium.launch(
  process.env.RECON_SWEEP_CHROMIUM
    ? { executablePath: process.env.RECON_SWEEP_CHROMIUM }
    : { channel: 'chrome' },
);
try {
  const page = await browser.newPage();
  const results = [await sweep(page, publicStates)];
  if (EMAIL && PASSWORD) {
    await signIn(page);
    results.push(await sweep(page, signedInStates));
  } else {
    console.log('note      signed-in screens skipped: set RECON_SWEEP_EMAIL and RECON_SWEEP_PASSWORD');
  }
  if (MFA_EMAIL && MFA_SECRET && PASSWORD) {
    await page.context().clearCookies();
    results.push(await sweep(page, secondFactorStates));
  } else {
    console.log('note      second-factor screens skipped: set RECON_SWEEP_MFA_EMAIL and RECON_SWEEP_MFA_SECRET');
  }
  const findings = results.flatMap((r) => r.findings);
  const checks = results.reduce((sum, r) => sum + r.checks, 0);
  for (const line of findings) console.log(line);
  console.log(`${checks} checks, ${findings.length} finding(s)`);
  process.exitCode = findings.length === 0 ? 0 : 1;
} finally {
  await browser.close();
}
