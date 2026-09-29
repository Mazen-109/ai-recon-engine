/**
 * T008 — the contrast gate.
 *
 * This test **parses the shipped `src/styles/tokens.css`** and computes WCAG 2.1 relative
 * luminance from the declarations it finds. It does not hold its own copy of the palette.
 *
 * That distinction is the whole point. A test that re-declares the colours in TypeScript
 * is easier to write and worth nothing: it proves the copy agrees with itself, and it
 * still passes the day someone edits the CSS and forgets the test. Parsing the stylesheet
 * means the only way to make this test pass is to ship values that actually pass.
 *
 * ## What it covers that nothing else can
 *
 * `a11y.test.tsx` has been titled "WCAG 2.1 AA" since Spec 001 while being structurally
 * incapable of measuring contrast — jsdom implements no layout or paint, so axe's
 * `color-contrast` rule short-circuits to "incomplete". The rule is disabled there
 * deliberately and that file now points here. Contrast does not need a browser; it needs
 * two colours and the relative-luminance formula.
 *
 * ## Deliberately *not* here
 *
 * A byte-equality assertion against a second copy of the token file. R5 deleted the
 * prototype that copy existed for, and a test asserting two files match when only one
 * exists is worse than no test, because it passes.
 *
 * ## Verifying the gate can fail
 *
 * A contrast test that cannot fail is worse than none, because it gets trusted. This one
 * was checked by mutation rather than by watching it go green — see PROJECT-LOG.md for
 * the run: degrading a text token fails naming the token and the ratio, deleting one dark
 * declaration fails naming it as one-sided, and changing one of the two dark blocks fails
 * naming the token that disagrees.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

// Read off disk rather than `import … from '…css?raw'`: vitest runs with `css: false`, so
// every CSS import — `?raw` included — resolves to an empty string. That would not have
// failed loudly; it would have parsed nothing and passed everything, which is precisely
// the false-assurance failure this file exists to prevent. The "parsed at all" test below
// is the backstop for the same class of mistake.
//
// The path is built with `node:path` rather than `new URL(relative, import.meta.url)`,
// which is the idiomatic form and wrong here: under the jsdom environment the global
// `URL` is jsdom's, and it resolves a relative reference against the *document* base —
// so that expression yields `http://localhost:3000/src/styles/tokens.css`.
const TOKENS_CSS = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), '../src/styles/tokens.css'),
  'utf8',
);

/* ------------------------------------------------------------------ *
 * A very small CSS reader.
 *
 * Enough to walk `selector { prop: value; … }` and one level of `@media`. Purpose-built
 * rather than borrowed: parsing a stylesheet this project authors and controls does not
 * justify a dependency, and the zero-dependency constraint is binding for this feature.
 * ------------------------------------------------------------------ */

interface Block {
  selector: string;
  context: string;
  declarations: Map<string, string>;
}

function normalize(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

function parseDeclarations(body: string): Map<string, string> {
  const declarations = new Map<string, string>();
  for (const chunk of body.split(';')) {
    const colon = chunk.indexOf(':');
    if (colon === -1) continue;
    const property = chunk.slice(0, colon).trim();
    const value = normalize(chunk.slice(colon + 1));
    if (property.length > 0 && value.length > 0) declarations.set(property, value);
  }
  return declarations;
}

function parseBlocks(css: string, context = ''): Block[] {
  const blocks: Block[] = [];
  let prelude = '';
  let index = 0;

  while (index < css.length) {
    const character = css[index] ?? '';
    if (character !== '{') {
      prelude += character;
      index += 1;
      continue;
    }

    let depth = 1;
    let end = index + 1;
    while (end < css.length && depth > 0) {
      if (css[end] === '{') depth += 1;
      else if (css[end] === '}') depth -= 1;
      end += 1;
    }

    const body = css.slice(index + 1, end - 1);
    const selector = normalize(prelude);

    if (selector.startsWith('@') && body.includes('{')) {
      blocks.push(...parseBlocks(body, selector));
    } else {
      blocks.push({ selector, context, declarations: parseDeclarations(body) });
    }

    prelude = '';
    index = end;
  }

  return blocks;
}

const BLOCKS = parseBlocks(TOKENS_CSS.replace(/\/\*[\s\S]*?\*\//g, ''));

function blockFor(selector: string, context = ''): Block {
  const found = BLOCKS.find((b) => b.selector === selector && b.context === context);
  if (!found) {
    const seen = BLOCKS.map((b) => `${b.context} ${b.selector}`.trim()).join('\n  ');
    throw new Error(`No block matched "${context} ${selector}".trim(). Parsed:\n  ${seen}`);
  }
  return found;
}

const DARK_MEDIA = '@media (prefers-color-scheme: dark)';

const light = blockFor(':root');
const darkFromMedia = blockFor(":root:not([data-appearance='light'])", DARK_MEDIA);
const darkFromAttribute = blockFor(":root[data-appearance='dark']");
const lightFromAttribute = blockFor(":root[data-appearance='light']");
const comfortable = blockFor(":root, :root[data-density='comfortable']");
const compact = blockFor(":root[data-density='compact']");

/* ------------------------------------------------------------------ *
 * Colour maths — WCAG 2.1, relative luminance and contrast ratio.
 * ------------------------------------------------------------------ */

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}

function luminance(hex: string): number {
  const body = hex.slice(1);
  const expanded =
    body.length === 3
      ? body
          .split('')
          .map((d) => d + d)
          .join('')
      : body;

  if (expanded.length !== 6) {
    throw new Error(
      `"${hex}" is not an opaque six-digit colour. Tokens used in a measured pair may not ` +
        `carry alpha: a ratio against a translucent value depends on what is behind it, ` +
        `which this test cannot know.`,
    );
  }

  const r = Number.parseInt(expanded.slice(0, 2), 16);
  const g = Number.parseInt(expanded.slice(2, 4), 16);
  const b = Number.parseInt(expanded.slice(4, 6), 16);
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

function ratio(foreground: string, background: string): number {
  const a = luminance(foreground);
  const b = luminance(background);
  const [hi, lo] = a > b ? [a, b] : [b, a];
  return (hi + 0.05) / (lo + 0.05);
}

const HEX = /^#[0-9a-fA-F]{3,8}$/;

function colourTokens(block: Block): Map<string, string> {
  const colours = new Map<string, string>();
  for (const [property, value] of block.declarations) {
    if (HEX.test(value)) colours.set(property, value);
  }
  return colours;
}

const LIGHT = colourTokens(light);
const DARK = colourTokens(darkFromAttribute);

/** `0.9375rem` and `44px` both resolve; anything else is a mistake worth failing on. */
function toPx(value: string): number {
  const match = /^(-?[\d.]+)(rem|px)$/.exec(value);
  if (!match) throw new Error(`Cannot size "${value}" — expected a rem or px length.`);
  const [, amount, unit] = match;
  if (amount === undefined || unit === undefined) throw new Error(`Cannot size "${value}".`);
  return unit === 'rem' ? Number(amount) * 16 : Number(amount);
}

function sizeOf(block: Block, property: string): number {
  const value = block.declarations.get(property);
  if (value === undefined) throw new Error(`${property} is not declared in ${block.selector}`);
  return toPx(value);
}

/* ------------------------------------------------------------------ *
 * The declared pairs.
 *
 * Only combinations the design actually renders. A matrix of every token against every
 * other would fail on pairs nothing puts together and would be silenced by exemptions,
 * which is how a contrast gate becomes a list of excuses.
 * ------------------------------------------------------------------ */

const SURFACES = ['--surface-base', '--surface-raised', '--surface-sunken', '--surface-overlay'];
const STATUSES = [
  '--status-verified',
  '--status-pending',
  '--status-warning',
  '--status-danger',
  '--status-neutral',
  '--status-unavailable',
];

/**
 * Which type size backs the pair.
 *
 * R10: density changes size, not colour — but it changes which text qualifies as large,
 * and the 3:1 large-text allowance does not apply to a label that compact mode drops
 * below the threshold. So the floor is derived from the **smallest** size the pair is
 * rendered at across both densities, not tested as two independent matrices.
 */
type SizeRole = 'body' | 'label' | 'display' | 'boundary';

interface Pair {
  fg: string;
  bg: string;
  role: SizeRole;
}

function textPairs(foregrounds: string[], backgrounds: string[], role: SizeRole = 'body'): Pair[] {
  return foregrounds.flatMap((fg) => backgrounds.map((bg) => ({ fg, bg, role })));
}

const PAIRS: Pair[] = [
  // Body copy, metadata, and technical values on every surface they are set on.
  ...textPairs(
    ['--text-primary', '--text-secondary', '--text-muted', '--text-technical'],
    SURFACES,
  ),

  // The tracked uppercase label register. Compact drops it to 10px, so R10 holds it to
  // the body floor rather than the large-text allowance — this pair is what makes that
  // rule executable rather than a paragraph in research.md.
  ...textPairs(['--text-secondary', '--text-muted'], ['--surface-base', '--surface-raised'], 'label'),

  // The monumental anchor. The one register genuinely large enough for the 3:1 allowance.
  ...textPairs(['--text-technical', '--text-primary'], ['--surface-base'], 'display'),

  // Text on a filled action.
  ...textPairs(
    ['--text-inverse'],
    [
      '--action-primary',
      '--action-primary-hover',
      '--action-primary-active',
      '--action-destructive',
      '--action-destructive-hover',
      '--action-destructive-active',
    ],
  ),

  // Secondary actions are a quiet surface, not a saturated fill, so they carry primary
  // text rather than inverse text.
  ...textPairs(
    ['--text-primary'],
    ['--action-secondary', '--action-secondary-hover', '--action-secondary-active'],
  ),

  // A disabled control must stay readable. `--text-muted` is explicitly not exempt from
  // the body floor — muted means quieter, not unreadable, and it is disproportionately
  // the text carrying timestamps and identifiers.
  ...textPairs(['--text-muted'], ['--action-disabled']),

  // Status is set as a glyph and a label on a hairline rule, never as a filled pill, so
  // every status token is measured as text.
  ...textPairs(STATUSES, ['--surface-base', '--surface-raised', '--surface-sunken']),

  // Boundaries. `--border-subtle` is held to the full 3:1 here and carries no exemption:
  // in this direction panels butt against each other and a hairline *is* the boundary,
  // so the contract's "3:1 where it is the only boundary" condition is always met.
  ...textPairs(
    ['--border-subtle', '--border-default', '--border-strong'],
    ['--surface-base', '--surface-raised', '--surface-sunken'],
    'boundary',
  ),
  ...textPairs(['--border-focus'], SURFACES, 'boundary'),

  // The accent used as a **mark** rather than as a fill — T051's tenant rule on the Readout
  // strip, the active navigation rule, and the selected row's leading edge.
  //
  // This pair had never been measured. Every other assertion about `--action-primary` sees
  // it as a button fill carrying `--text-inverse`, which says nothing about whether a 3px
  // rule of it is visible against the surface it is drawn on. It was the number the Phase C
  // accent gate printed by hand and then left in a document.
  //
  // Note what this floor does *not* catch: the indigo it replaced measured 3.43:1 here and
  // would have passed. Its problem was never the floor — see the balance test below.
  ...textPairs(
    ['--action-primary'],
    ['--surface-base', '--surface-raised', '--surface-overlay'],
    'boundary',
  ),
];

const APPEARANCES = [
  { name: 'light', tokens: LIGHT },
  { name: 'dark', tokens: DARK },
] as const;

/* ------------------------------------------------------------------ *
 * The tests.
 * ------------------------------------------------------------------ */

describe('the token file parsed at all', () => {
  // Without this, a parser that silently returned nothing would make every case below
  // vacuously pass — the exact shape of failure `test_metrics_emission.py` was written
  // to close on the backend.
  it('found both palettes and a plausible number of colour tokens', () => {
    expect(LIGHT.size).toBeGreaterThanOrEqual(25);
    expect(DARK.size).toBeGreaterThanOrEqual(25);
    expect(PAIRS.length).toBeGreaterThanOrEqual(60);
  });
});

describe('every colour token defines both appearances', () => {
  it('has no light-only token', () => {
    const missing = [...LIGHT.keys()].filter((token) => !DARK.has(token));
    expect(missing, `declared for light but not dark: ${missing.join(', ')}`).toEqual([]);
  });

  it('has no dark-only token', () => {
    const missing = [...DARK.keys()].filter((token) => !LIGHT.has(token));
    expect(missing, `declared for dark but not light: ${missing.join(', ')}`).toEqual([]);
  });
});

describe('the duplicated appearance blocks agree', () => {
  // Vanilla CSS cannot share one declaration list between a media query and an attribute
  // selector, so the dark palette is written twice. That duplication is safe only while
  // something checks it; this is that something.
  it('the media-query dark block matches the attribute dark block', () => {
    const fromMedia = colourTokens(darkFromMedia);
    const disagreeing = [...DARK.entries()]
      .filter(([token, value]) => fromMedia.get(token) !== value)
      .map(([token, value]) => `${token}: ${value} vs ${fromMedia.get(token) ?? 'undeclared'}`);
    expect(disagreeing, `dark blocks disagree — edit both or neither:\n${disagreeing.join('\n')}`)
      .toEqual([]);
  });

  it('the attribute light block matches the :root light palette', () => {
    const fromAttribute = colourTokens(lightFromAttribute);
    const disagreeing = [...LIGHT.entries()]
      .filter(([token, value]) => fromAttribute.get(token) !== value)
      .map(([token, value]) => `${token}: ${value} vs ${fromAttribute.get(token) ?? 'undeclared'}`);
    expect(disagreeing, `light blocks disagree:\n${disagreeing.join('\n')}`).toEqual([]);
  });
});

describe('an explicit appearance wins in both directions', () => {
  it('the dark media query excludes an explicit light choice', () => {
    // Honouring the system preference while ignoring "I want light on a dark machine" is
    // the common half of this bug, and it is invisible to a colour computation.
    expect(darkFromMedia.selector).toContain(":not([data-appearance='light'])");
    expect(darkFromMedia.context).toBe(DARK_MEDIA);
  });

  it('an explicit dark choice does not need the system preference', () => {
    expect(darkFromAttribute.context).toBe('');
  });
});

describe('both densities declare the full set', () => {
  const DENSITY_TOKENS = [
    '--density-row-height',
    '--density-pad-y',
    '--density-pad-x',
    '--density-label-size',
    '--density-gap',
  ];

  it.each(DENSITY_TOKENS)('%s is declared in both densities', (token) => {
    expect(comfortable.declarations.get(token), `comfortable is missing ${token}`).toBeDefined();
    expect(compact.declarations.get(token), `compact is missing ${token}`).toBeDefined();
  });

  it('compact is actually denser', () => {
    // A density control that changes nothing is worse than none: it makes a promise the
    // interface does not keep, and no colour or a11y assertion would notice.
    expect(sizeOf(compact, '--density-row-height')).toBeLessThan(
      sizeOf(comfortable, '--density-row-height'),
    );
    expect(sizeOf(compact, '--density-pad-y')).toBeLessThan(sizeOf(comfortable, '--density-pad-y'));
  });
});

describe('WCAG 2.1 AA contrast, computed from the shipped tokens', () => {
  const LARGE_TEXT_PX = 24;

  /**
   * The smallest size this pair is ever rendered at, across both densities.
   *
   * `--size-display` and `--size-md` are density-independent; `--density-label-size` is
   * not, which is exactly why the minimum is taken rather than the comfortable value.
   */
  function smallestRenderedPx(role: SizeRole): number {
    switch (role) {
      case 'display':
        return sizeOf(light, '--size-display');
      case 'label':
        return Math.min(
          sizeOf(comfortable, '--density-label-size'),
          sizeOf(compact, '--density-label-size'),
        );
      default:
        return sizeOf(light, '--size-md');
    }
  }

  function floorFor(role: SizeRole): number {
    // UI boundaries take 3:1 regardless of any type size.
    if (role === 'boundary') return 3;
    return smallestRenderedPx(role) >= LARGE_TEXT_PX ? 3 : 4.5;
  }

  for (const { name, tokens } of APPEARANCES) {
    describe(`${name} appearance`, () => {
      it.each(PAIRS)(`$fg on $bg ($role)`, ({ fg, bg, role }) => {
        const foreground = tokens.get(fg);
        const background = tokens.get(bg);

        // A one-sided token is reported by name above; here it would otherwise surface as
        // an unreadable "cannot read properties of undefined".
        expect(foreground, `${fg} is not declared for ${name}`).toBeDefined();
        expect(background, `${bg} is not declared for ${name}`).toBeDefined();
        if (foreground === undefined || background === undefined) return;

        const floor = floorFor(role);
        const measured = ratio(foreground, background);

        expect(
          Number(measured.toFixed(2)),
          `${fg} (${foreground}) on ${bg} (${background}) in ${name} is ` +
            `${measured.toFixed(2)}:1, below the ${String(floor)}:1 floor for ${role}`,
        ).toBeGreaterThanOrEqual(floor);
      });
    });
  }
});

/* ------------------------------------------------------------------ *
 * Balance between the appearances.
 *
 * Added 2026-08-04, from a failure a floor cannot express.
 *
 * `design-brief.md` §3 says light and dark are peers, not inversions. Every assertion above
 * checks each appearance against a threshold *independently*, so a token can clear the floor
 * in both and still be twice as prominent in one — which is exactly what shipped: the deep
 * indigo accent measured 8.71:1 in light and 3.43:1 in dark, both passing, while dark is the
 * documented leading appearance. A night-working practitioner could not find the primary
 * action as fast as a daytime one, and no test said a word.
 *
 * The property is a *relationship between the two palettes*, so it needs its own assertion.
 * ------------------------------------------------------------------ */

describe('the accent is comparably prominent in both appearances', () => {
  // Deliberately loose. This is not a claim that the two palettes should measure the same —
  // they are chosen independently against the same floors, and some spread is the point of
  // them being peers rather than inversions. It is a guard against the spread becoming a
  // difference of kind. Indigo sat at 2.54x and read as a different design in each mode.
  const MAX_SPREAD = 2;

  it.each(['--surface-base', '--surface-raised'])(
    'accent-as-mark on %s is within %sx between light and dark',
    (surface) => {
      const inLight = ratio(LIGHT.get('--action-primary') ?? '', LIGHT.get(surface) ?? '');
      const inDark = ratio(DARK.get('--action-primary') ?? '', DARK.get(surface) ?? '');
      const spread = Math.max(inLight, inDark) / Math.min(inLight, inDark);

      expect(
        Number(spread.toFixed(2)),
        `the accent measures ${inLight.toFixed(2)}:1 on ${surface} in light and ` +
          `${inDark.toFixed(2)}:1 in dark — a ${spread.toFixed(2)}x spread. The primary action ` +
          `would be materially louder in one appearance than the other, and dark is the one ` +
          `the product leads with.`,
      ).toBeLessThanOrEqual(MAX_SPREAD);
    },
  );
});
