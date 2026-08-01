/**
 * T007 — the contrast gate for the Spec 002 token layer.
 *
 * `a11y.test.tsx` is titled "WCAG 2.1 AA" but cannot measure contrast: jsdom implements
 * no layout or paint, so axe's `color-contrast` rule short-circuits to "incomplete" and
 * a green tick there would measure nothing. That gap is what this file closes.
 *
 * The approach matters. This test parses `src/styles/tokens.css` — the actual shipped
 * file — and computes WCAG 2.1 relative luminance from the declarations it finds. It does
 * not re-declare the palette in TypeScript, because a test holding its own copy of the
 * values only ever proves that the copy agrees with itself; the day someone edits the CSS
 * and not the test, it would still pass.
 *
 * Three independent things are enforced:
 *
 *  1. Every colour token is declared in **both** appearances. A one-sided token fails by
 *     name — that is the failure mode where dark mode silently inherits a light value.
 *  2. Declared pairs clear their WCAG floors: 4.5:1 for text, 4.5:1 for `--text-inverse`
 *     on an action fill, 3:1 for UI boundaries.
 *  3. `design/tokens.css` and `src/styles/tokens.css` stay byte-identical (research.md R5).
 *
 * `--border-subtle` is deliberately exempt from the 3:1 boundary floor and is asserted
 * separately, at a visibility floor only. Its role is a divider between rows that are also
 * separated by spacing — never a sole boundary, which is the condition the contract
 * attaches to it ("3:1 where it is the only boundary"). Darkening it to 3:1 would make it
 * indistinguishable from `--border-default` and collapse two roles into one. The exemption
 * is narrow, named, and lives here rather than in a reviewer's memory.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const APP_TOKENS = resolve(here, '../src/styles/tokens.css');
const DESIGN_TOKENS = resolve(
  here,
  '../../specs/002-ui-design-foundation/design/tokens.css',
);

// ---------------------------------------------------------------- WCAG 2.1 maths

/** WCAG 2.1 relative luminance of an 8-bit sRGB channel. */
function channelLuminance(value: number): number {
  const s = value / 255;
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

/** Parses `#rgb` and `#rrggbb`. Non-hex values are rejected by the caller. */
function parseHex(colour: string): [number, number, number] {
  const raw = colour.trim().replace('#', '');
  const full = raw.length === 3 ? raw.replace(/(.)/g, '$1$1') : raw;
  if (!/^[0-9a-f]{6}$/i.test(full)) throw new Error(`not a hex colour: ${colour}`);
  // Indexed one at a time rather than mapped: under `noUncheckedIndexedAccess` a mapped
  // array is `(number | undefined)[]`, and widening it with a cast would hide exactly the
  // parse failure this function exists to catch.
  return [
    parseInt(full.slice(0, 2), 16),
    parseInt(full.slice(2, 4), 16),
    parseInt(full.slice(4, 6), 16),
  ];
}

function relativeLuminance(colour: string): number {
  const [r, g, b] = parseHex(colour);
  return (
    0.2126 * channelLuminance(r) +
    0.7152 * channelLuminance(g) +
    0.0722 * channelLuminance(b)
  );
}

/** WCAG 2.1 contrast ratio. Order-independent: the lighter colour is the numerator. */
function contrastRatio(a: string, b: string): number {
  const first = relativeLuminance(a);
  const second = relativeLuminance(b);
  return (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05);
}

// ---------------------------------------------------------------- parsing tokens.css

type Tokens = Record<string, string>;

const source = readFileSync(APP_TOKENS, 'utf8');

/**
 * Extracts the custom-property declarations from one brace-delimited block, located by a
 * marker unique to that block. Deliberately simple: the file is authored by hand and its
 * structure is fixed by `contracts/design-tokens.md`, so a full CSS parser would add a
 * dependency to read four known blocks.
 */
function blockAfter(marker: string): Tokens {
  const start = source.indexOf(marker);
  if (start === -1) throw new Error(`token block not found: ${marker}`);
  const open = source.indexOf('{', start);
  // Walk braces so the nested `:root` inside the @media block terminates correctly.
  let depth = 0;
  let end = open;
  for (let i = open; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') {
      depth -= 1;
      if (depth === 0) {
        end = i;
        break;
      }
    }
  }
  const body = source.slice(open + 1, end);
  const tokens: Tokens = {};
  for (const match of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/gi)) {
    const [, name, value] = match;
    // Both groups are non-optional in the pattern, so this only guards the type. A
    // declaration that somehow matched without them is not one we can record.
    if (name === undefined || value === undefined) continue;
    tokens[name] = value.trim();
  }
  return tokens;
}

const rootBlock = blockAfter(':root {');
const mediaDark = blockAfter('@media (prefers-color-scheme: dark)');
const explicitDark = blockAfter(":root[data-appearance='dark']");
const explicitLight = blockAfter(":root[data-appearance='light']");

const isColour = (value: string): boolean =>
  value.startsWith('#') || value.startsWith('rgba(') || value.startsWith('rgb(');

/** Hex-only: ratios are undefined for the translucent scrim, which is asserted separately. */
const isOpaqueHex = (value: string): boolean => value.startsWith('#');

/**
 * Colour tokens only. Shadows are excluded on purpose: `0 1px 2px rgba(...)` is a
 * composite value with no single foreground to measure, and its own appearance rule is
 * that dark elevation is carried by surface value rather than shadow. The filter is
 * applied to both appearances so the completeness check compares like with like.
 */
const coloursOnly = (block: Tokens): Tokens =>
  Object.fromEntries(Object.entries(block).filter(([, v]) => isColour(v)));

const light: Tokens = coloursOnly(rootBlock);
const dark: Tokens = coloursOnly(explicitDark);

const SURFACES = ['--surface-base', '--surface-raised', '--surface-sunken'] as const;
const TEXT_45 = [
  '--text-primary',
  '--text-secondary',
  '--text-muted',
  '--text-technical',
] as const;
const BOUNDARIES_3 = ['--border-default', '--border-strong', '--border-focus'] as const;
const STATUS_3 = [
  '--status-verified',
  '--status-pending',
  '--status-warning',
  '--status-danger',
  '--status-neutral',
  '--status-unavailable',
] as const;
const FILLS = ['--action-primary', '--action-destructive'] as const;

const APPEARANCES: ReadonlyArray<readonly [string, Tokens]> = [
  ['light', light],
  ['dark', dark],
];

/**
 * Reads a token, failing loudly when it is absent. A silent `undefined` here would reach
 * `parseHex` and surface as an unreadable parse error naming no token; this names it.
 */
function valueOf(tokens: Tokens, name: string): string {
  const value = tokens[name];
  if (value === undefined) throw new Error(`token not declared: ${name}`);
  return value;
}

// ---------------------------------------------------------------- the gate

describe('token layer — both appearances are complete', () => {
  it('declares every colour token in both appearances', () => {
    const lightNames = Object.keys(light).sort();
    const darkNames = Object.keys(dark).sort();

    const missingFromDark = lightNames.filter((n) => !darkNames.includes(n));
    const missingFromLight = darkNames.filter((n) => !lightNames.includes(n));

    // Named, not counted: "3 tokens missing" sends you hunting; the names do not.
    expect(missingFromDark, 'declared in light but not dark').toEqual([]);
    expect(missingFromLight, 'declared in dark but not light').toEqual([]);
  });

  it('gives an explicit light choice the same values as the default light appearance', () => {
    // Without this, `:root` and `[data-appearance='light']` drift apart and a user who
    // explicitly picks light gets a subtly different product from one who never chose.
    for (const [name, value] of Object.entries(light)) {
      expect(explicitLight[name], `${name} under an explicit light choice`).toBe(value);
    }
  });

  it('gives a system dark preference the same values as an explicit dark choice', () => {
    for (const [name, value] of Object.entries(dark)) {
      expect(mediaDark[name], `${name} under a system dark preference`).toBe(value);
    }
  });
});

describe.each(APPEARANCES)('contrast — %s appearance', (appearance, tokens) => {
  it.each(SURFACES)(`text meets 4.5:1 on %s`, (surface) => {
    for (const text of TEXT_45) {
      const ratio = contrastRatio(valueOf(tokens, text), valueOf(tokens, surface));
      expect(
        ratio,
        `${text} on ${surface} in ${appearance} is ${ratio.toFixed(2)}:1`,
      ).toBeGreaterThanOrEqual(4.5);
    }
  });

  it.each(SURFACES)('UI boundaries meet 3:1 on %s', (surface) => {
    for (const border of BOUNDARIES_3) {
      const ratio = contrastRatio(valueOf(tokens, border), valueOf(tokens, surface));
      expect(
        ratio,
        `${border} on ${surface} in ${appearance} is ${ratio.toFixed(2)}:1`,
      ).toBeGreaterThanOrEqual(3);
    }
  });

  it.each(SURFACES)('status colours meet 3:1 on %s', (surface) => {
    for (const status of STATUS_3) {
      const ratio = contrastRatio(valueOf(tokens, status), valueOf(tokens, surface));
      expect(
        ratio,
        `${status} on ${surface} in ${appearance} is ${ratio.toFixed(2)}:1`,
      ).toBeGreaterThanOrEqual(3);
    }
  });

  it('inverse text meets 4.5:1 on every action fill', () => {
    for (const fill of FILLS) {
      const ratio = contrastRatio(valueOf(tokens, '--text-inverse'), valueOf(tokens, fill));
      expect(
        ratio,
        `--text-inverse on ${fill} in ${appearance} is ${ratio.toFixed(2)}:1`,
      ).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('keeps the focus ring visible against both adjacent surfaces', () => {
    // The ring is the only affordance a keyboard user has. It is checked against the
    // raised surface as well as the page, because a focused control inside a card sits
    // on one and is outlined against the other.
    for (const surface of ['--surface-base', '--surface-raised'] as const) {
      const ratio = contrastRatio(valueOf(tokens, '--border-focus'), valueOf(tokens, surface));
      expect(
        ratio,
        `--border-focus on ${surface} in ${appearance} is ${ratio.toFixed(2)}:1`,
      ).toBeGreaterThanOrEqual(3);
    }
  });

  it('keeps --border-subtle visible, under its documented exemption', () => {
    // Exempt from 3:1 by role, not by convenience — see the header note. It must still
    // be perceivable, or it is not a divider at all.
    for (const surface of SURFACES) {
      const ratio = contrastRatio(valueOf(tokens, '--border-subtle'), valueOf(tokens, surface));
      expect(
        ratio,
        `--border-subtle on ${surface} in ${appearance} is ${ratio.toFixed(2)}:1`,
      ).toBeGreaterThanOrEqual(1.5);
    }
  });

  it('uses role names, never appearance or value names', () => {
    // `--dark-bg` becomes a lie in light appearance; `--blue-500` becomes one the moment
    // the value is tuned. A token that lies in its own name is worse than a literal.
    for (const name of Object.keys(tokens)) {
      expect(name, `${name} names an appearance or a raw value`).not.toMatch(
        /--(grey|gray|blue|red|green|teal|orange|clay|navy|white|black)-|-(dark|light)-|^--dark|^--light/,
      );
    }
  });

  it('declares every colour token as a hex or rgba literal', () => {
    for (const [name, value] of Object.entries(tokens)) {
      if (!isColour(value)) continue;
      expect(
        isOpaqueHex(value) || value.startsWith('rgba('),
        `${name} is ${value}`,
      ).toBe(true);
    }
  });
});

describe('token layer — the prototype and the application cannot drift', () => {
  it('keeps design/tokens.css byte-identical to src/styles/tokens.css', () => {
    // The prototype opens as static files with no server, so it cannot import from the
    // app. Copying is the only mechanism that serves both; this assertion is what stops
    // the copy from quietly aging (research.md R5).
    const design = readFileSync(DESIGN_TOKENS);
    const app = readFileSync(APP_TOKENS);
    expect(
      design.equals(app),
      'design/tokens.css and frontend/src/styles/tokens.css have diverged — copy one over the other',
    ).toBe(true);
  });
});
