/**
 * Seeds one confirmed account with the data `sweep-live-dom.mjs` needs to reach every Spec 003
 * screen: a project, a target of each kind, a grant and an exclusion. Used by CI's sweep job;
 * runnable locally against the dev stack.
 *
 * Confirmation goes through the real link, read from the backend's `filesystem` email adapter
 * (`EMAIL_ADAPTER=filesystem`, `MAIL_OUTPUT_DIR`) — not a database write, so the account is
 * confirmed the way a user's is.
 *
 *   RECON_SWEEP_MAIL_DIR=../backend/.mail node scripts/sweep-seed.mjs
 *
 * Prints `RECON_SWEEP_EMAIL=…` and `RECON_SWEEP_PASSWORD=…` lines, the shape `$GITHUB_ENV`
 * takes, so the sweep can read them.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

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
  if (response.status !== expect) {
    throw new Error(`${method} ${path} → ${response.status}, expected ${expect}: ${text}`);
  }
  return text ? JSON.parse(text) : null;
}

async function confirmationToken() {
  const marker = EMAIL.replace('@', '_at_');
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
  throw new Error(`no confirmation mail for ${EMAIL} in ${MAIL_DIR}`);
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

console.log(`RECON_SWEEP_EMAIL=${EMAIL}`);
console.log(`RECON_SWEEP_PASSWORD=${PASSWORD}`);
