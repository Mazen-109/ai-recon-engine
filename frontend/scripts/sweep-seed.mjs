/**
 * Seeds one confirmed account with the data `sweep-live-dom.mjs` needs to reach every Spec 003
 * screen: a project, a target of each kind, a grant and an exclusion. Used by CI's sweep job;
 * runnable locally against the dev stack.
 *
 * Spec 004 (T091) adds one scan in each terminal state, so the histories, the dashboard panel
 * and the scan detail are swept populated, with Blocked and Failed side by side. The worker
 * must be running with these resolver overrides, which CI's job sets, so no scan sends a
 * real DNS query:
 *
 *   DEV_RESOLVER_OVERRIDES="ok.sweep-fixture-example.com=1.1.1.1;denied.sweep-fixture-example.com=10.0.0.1;gone.sweep-fixture-example.com="
 *
 * Confirmation goes through the real link, read from the backend's `filesystem` email adapter
 * (`EMAIL_ADAPTER=filesystem`, `MAIL_OUTPUT_DIR`) — not a database write, so the account is
 * confirmed the way a user's is.
 *
 *   RECON_SWEEP_MAIL_DIR=../backend/.mail node scripts/sweep-seed.mjs
 *
 * Spec 005 (T059) adds a second account with an authenticator, so the second sign-in step
 * and the security settings are swept as an enrolled user sees them. A separate account,
 * because the first one must keep signing in with its password alone for every other
 * screen. Its base32 secret is printed so the sweep can compute the codes.
 *
 * Prints `RECON_SWEEP_EMAIL=…` and `RECON_SWEEP_PASSWORD=…` lines, the shape `$GITHUB_ENV`
 * takes, so the sweep can read them.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

import { totp } from './sweep-totp.mjs';

const API = process.env.RECON_SWEEP_API ?? 'http://127.0.0.1:8000/api/v1';
const MAIL_DIR = process.env.RECON_SWEEP_MAIL_DIR ?? '../backend/.mail';
const EMAIL = `sweep-${Date.now()}@example.com`;
const PASSWORD = `Sweep!${Date.now()}-long-enough`;

async function call(method, path, { token, body, expect } = {}) {
  const response = await fetch(`${API}${path}`, {
    method,
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  const expected = Array.isArray(expect) ? expect : [expect];
  if (!expected.includes(response.status)) {
    throw new Error(`${method} ${path} → ${response.status}, expected ${expect}: ${text}`);
  }
  return text ? JSON.parse(text) : null;
}

async function confirmationToken(email = EMAIL) {
  const marker = email.replace('@', '_at_');
  for (let attempt = 0; attempt < 40; attempt += 1) {
    let files = [];
    try {
      files = readdirSync(MAIL_DIR).filter((name) => name.includes(marker));
    } catch {
      // The adapter creates the directory on first send.
    }
    if (files.length > 0) {
      const mail = JSON.parse(readFileSync(join(MAIL_DIR, files[0]), 'utf8'));
      const match = /token=([A-Za-z0-9_-]+)/.exec(mail.text_body);
      if (match) return match[1];
    }
    await sleep(250);
  }
  throw new Error(`no confirmation mail for ${email} in ${MAIL_DIR}`);
}

await call('POST', '/auth/register', { body: { email: EMAIL, password: PASSWORD }, expect: 202 });
await call('POST', '/auth/confirm-email', { body: { token: await confirmationToken() }, expect: 200 });
const { access_token: token } = await call('POST', '/auth/login', {
  body: { email: EMAIL, password: PASSWORD },
  expect: 200,
});

const statement = await call('GET', '/attestation-statement', { token, expect: 200 });
const attestation = { affirmed: true, statement_version: statement.version };
const project = await call('POST', '/projects', {
  token,
  body: { name: 'Sweep fixture', description: 'Seeded for the live-DOM sweep' },
  expect: 201,
});

// Routable values only: the validator refuses documentation and reserved space by design.
// The long domain is there to exercise wrapping at 375px.
const targets = [
  ['domain', 'shop.sweep-fixture-example.com'],
  ['domain', 'a-very-long-subdomain-name-for-overflow-testing.staging.eu-west.sweep-fixture-example.com'],
  ['address', '1.1.1.1'],
  ['range', '1.1.1.0/24'],
  ['range', '2606:4700::/48'],
];
const ids = {};
for (const [kind, value] of targets) {
  const created = await call('POST', `/projects/${project.id}/targets`, {
    token,
    body: { kind, value, attestation, labels: ['prod'] },
    expect: 201,
  });
  ids[value] = created.id;
}
await call('POST', `/projects/${project.id}/targets/${ids['1.1.1.0/24']}/exclusions`, {
  token,
  body: { kind: 'address', value: '1.1.1.7' },
  expect: 201,
});

const now = new Date();
const grant = await call('POST', '/authorization-grants', {
  token,
  body: {
    kind: 'bounty_program',
    name: 'Sweep fixture bounty',
    evidence: { kind: 'url', ref: 'https://sweep-fixture-example.com/security/bounty' },
    scope_statement: '*.sweep-fixture-example.com and 1.1.1.0/24 are in scope.',
    scope: ['sweep-fixture-example.com', '1.1.1.0/24'],
    effective_from: now.toISOString(),
    expires_at: new Date(now.getTime() + 90 * 86_400_000).toISOString(),
  },
  expect: 201,
});
await call('POST', `/authorization-grants/${grant.id}/exclusions`, {
  token,
  body: { kind: 'domain', value: 'admin.sweep-fixture-example.com' },
  expect: 201,
});

// ── Spec 004 (T091): one scan per terminal state ──────────────────────────────────────
// Each outcome comes from what the worker's resolver answers for the name, through the
// override table above: an address that clears the denylist (Succeeded), a private one
// (Blocked, denied_by_denylist), and no records (Failed, unresolvable). Cancelled is a scan
// cancelled while it is still Queued; the relay's 500 ms poll leaves time for that.
const scanTargets = {
  succeeded: 'ok.sweep-fixture-example.com',
  blocked: 'denied.sweep-fixture-example.com',
  failed: 'gone.sweep-fixture-example.com',
  cancelled: '1.1.1.2',
};
const scans = {};
for (const [outcome, value] of Object.entries(scanTargets)) {
  const kind = value.includes('.sweep-') ? 'domain' : 'address';
  const targetsPath = `/projects/${project.id}/targets`;
  const target = await call('POST', targetsPath, {
    token,
    body: { kind, value, attestation },
    expect: 201,
  });
  // `call` sends no If-Match, so this one is sent by hand.
  const attached = await fetch(`${API}${targetsPath}/${target.id}/authorization`, {
    method: 'PUT',
    headers: {
      'content-type': 'application/json',
      authorization: `Bearer ${token}`,
      'if-match': String(target.version),
    },
    body: JSON.stringify({ grant_id: grant.id }),
  });
  if (attached.status !== 200) {
    throw new Error(`attaching the grant to ${value} → ${attached.status}: ${await attached.text()}`);
  }
  const scan = await call('POST', `${targetsPath}/${target.id}/scans`, { token, expect: 202 });
  if (outcome === 'cancelled') {
    // 200 if it was still Queued (Cancelled at once), 202 if a worker had it (Cancelling).
    await call('POST', `/scans/${scan.id}/cancellation`, { token, expect: [200, 202] });
  }
  scans[outcome] = scan.id;
}

const TERMINAL = new Set(['succeeded', 'failed', 'blocked', 'cancelled']);
for (const [outcome, id] of Object.entries(scans)) {
  let state = null;
  for (let attempt = 0; attempt < 120 && !TERMINAL.has(state); attempt += 1) {
    ({ state } = await call('GET', `/scans/${id}`, { token, expect: 200 }));
    if (!TERMINAL.has(state)) await sleep(250);
  }
  if (state !== outcome) {
    throw new Error(
      `the ${outcome} scan ended ${state ?? 'never'}: is a worker running with DEV_RESOLVER_OVERRIDES?`,
    );
  }
}

console.log(`RECON_SWEEP_EMAIL=${EMAIL}`);
console.log(`RECON_SWEEP_PASSWORD=${PASSWORD}`);
console.log(`RECON_SWEEP_SCANS=${Object.entries(scans).map(([o, id]) => `${o}:${id}`).join(',')}`);

const MFA_EMAIL = `sweep-mfa-${Date.now()}@example.com`;
await call('POST', '/auth/register', { body: { email: MFA_EMAIL, password: PASSWORD }, expect: 202 });
await call('POST', '/auth/confirm-email', {
  body: { token: await confirmationToken(MFA_EMAIL) },
  expect: 200,
});
const { access_token: mfaToken } = await call('POST', '/auth/login', {
  body: { email: MFA_EMAIL, password: PASSWORD },
  expect: 200,
});
const { totp_secret: mfaSecret } = await call('POST', '/me/second-factors', {
  token: mfaToken,
  body: { kind: 'totp' },
  expect: 201,
});
await call('POST', '/me/second-factors/totp/proof', {
  token: mfaToken,
  body: { code: totp(mfaSecret), acknowledged_recovery_terms: true },
  expect: 200,
});
console.log(`RECON_SWEEP_MFA_EMAIL=${MFA_EMAIL}`);
console.log(`RECON_SWEEP_MFA_SECRET=${mfaSecret}`);
