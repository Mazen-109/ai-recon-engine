/**
 * Every route is reachable, and every link lands on a route.
 *
 * `/settings/sessions` shipped with no link from anywhere and rendered perfectly when
 * visited directly, so every test passed (PROJECT-LOG.md, 2026-08-06). Route coverage proves
 * a page renders; it says nothing about whether a user can get there. This asks the second
 * question, statically: each path `routes.tsx` declares must be the target of at least one
 * link in `src/` outside the route table, and each link target must be a declared path.
 *
 * Static on purpose. Rendering every screen in every auth state to collect its anchors
 * would re-test what the screen suites already test, and would still miss a link that only
 * appears in a state nobody rendered. What the original bug lacked was a *reference*, and a
 * reference is a string in the source.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = resolve(HERE, '../src');
const ROUTES = join(SRC, 'routes.tsx');
const EMAIL_TEMPLATES = resolve(HERE, '../../backend/src/services/email/templates.py');
const SMS_TEMPLATES = resolve(HERE, '../../backend/src/services/sms/templates.py');

/**
 * Declared paths no in-app link reaches, each for a stated reason. Adding one here is a
 * claim that the route is reached some other way — make it only with that way named.
 */
const REACHED_OTHERWISE: Record<string, string> = {
  '/confirm-email': 'reached from the confirmation email; asserted against the template below',
  '/recovery/cancel':
    'reached from a recovery announcement, by email or text; asserted against the templates below',
  '/_styleguide': 'a development review surface, mounted only under import.meta.env.DEV',
};

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}

/** `path="/x"` literals in the route table; `/x/*` reduced to `/x`, the catch-all dropped. */
function declaredPaths(): string[] {
  const table = readFileSync(ROUTES, 'utf8');
  const paths = [...table.matchAll(/\bpath="([^"]+)"/g)].map((m) => m[1] ?? '');
  return [...new Set(paths.filter((p) => p !== '*').map((p) => p.replace(/\/\*$/, '')))];
}

/** `to="/x"`, `to: '/x'`, `href="/x"` and `navigate('/x')` everywhere but the route table. */
function linkTargets(): Map<string, string[]> {
  const pattern = /(?:\bto=|\bto:\s*|\bhref=|\bnavigate\()\{?\s*["'`](\/[^"'`?#]*)/g;
  const targets = new Map<string, string[]>();
  for (const file of sourceFiles(SRC)) {
    if (file === ROUTES) continue;
    for (const match of readFileSync(file, 'utf8').matchAll(pattern)) {
      const target = match[1] ?? '';
      targets.set(target, [...(targets.get(target) ?? []), relative(SRC, file)]);
    }
  }
  return targets;
}

describe('route reachability', () => {
  const declared = declaredPaths();
  const targets = linkTargets();

  it('finds the route table and the links it is checking', () => {
    // Guards the two regexes: if either stops matching, every assertion below passes on
    // an empty set. Both floors are below today's counts, not equal to them.
    expect(declared.length).toBeGreaterThanOrEqual(8);
    expect(targets.size).toBeGreaterThanOrEqual(6);
  });

  it.each(declared.filter((p) => !(p in REACHED_OTHERWISE)))(
    '%s is the target of at least one link',
    (path) => {
      expect(targets.has(path), `no link in src/ reaches ${path}`).toBe(true);
    },
  );

  it('every link lands on a declared route', () => {
    const dead = [...targets.keys()].filter((target) => !declared.includes(target));
    expect(dead, `links to undeclared paths: ${JSON.stringify(dead)}`).toEqual([]);
  });

  it('every exemption is still a declared route', () => {
    // A stale exemption would silently cover a future route that reuses the name.
    for (const path of Object.keys(REACHED_OTHERWISE)) expect(declared).toContain(path);
  });

  it('the recovery announcements link to /recovery/cancel', () => {
    // Spec 005 T050. The exemption above is only true while the announcements say so.
    expect(readFileSync(EMAIL_TEMPLATES, 'utf8')).toContain("_link('/recovery/cancel'");
    expect(readFileSync(SMS_TEMPLATES, 'utf8')).toContain('/recovery/cancel?token=');
  });

  it('the confirmation email links to /confirm-email', () => {
    // The exemption above is only true while the email says so.
    expect(readFileSync(EMAIL_TEMPLATES, 'utf8')).toContain("_link('/confirm-email'");
  });
});
