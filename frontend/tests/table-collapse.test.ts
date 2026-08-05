/**
 * The mobile card collapse, guarded at the stylesheet rather than at the render.
 *
 * ## Why this is not a rendering test
 *
 * `Table` collapses to the value card below 640px by setting `display: block` on the table's
 * box chain. Whether that *works* is a layout question, and vitest runs under jsdom, which
 * implements no layout — a rendering assertion here would measure nothing, for the same
 * reason `primitives.test.tsx` refuses to read a class name and `a11y.test.tsx` leaves axe's
 * colour-contrast rule disabled. So this parses the stylesheet and asserts the invariant that
 * makes the layout correct, which is a thing a file *can* be checked for.
 *
 * ## The invariant, and the bug that motivated it
 *
 * CSS table layout is established by the whole ancestor chain, not by one element. A `tbody`
 * left at its default `table-row-group` keeps a table formatting context alive, and inside
 * one a `display: block` row is still sized by the anonymous table box — so it shrinks to fit
 * its content instead of filling the column.
 *
 * That is exactly what shipped. `tbody` was the one link missing from the reset, and on a
 * 390px viewport the cards measured **208px inside a 343px container** — 39% of the width
 * discarded, on the screen with the least width to spare. Found at T049 on 2026-08-05 by
 * measuring the rendered page; nothing in the suite noticed, because nothing in the suite
 * has a layout engine.
 *
 * The rule this encodes: **every element in the table's box chain must appear in the reset.**
 * Reset the row without its parent and you get a card that looks deliberate and is not.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

const CSS = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), '../src/components/Table.module.css'),
  'utf8',
);

const TSX = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), '../src/components/Table.tsx'),
  'utf8',
);

/** The breakpoint R8 puts the collapse at. Named here so a change to it fails loudly. */
const MOBILE_QUERY = '@media (max-width: 639.98px)';

/**
 * Every element that participates in table layout, with the class the component puts on it.
 * `td`/`th` are leaves, but a cell left as `table-cell` is still laid out by the table box,
 * so they belong in the chain too.
 */
const BOX_CHAIN: { element: string; className: string }[] = [
  { element: 'table', className: 'table' },
  { element: 'thead', className: 'head' },
  { element: 'tbody', className: 'body' },
  { element: 'tr', className: 'row' },
  { element: 'td', className: 'cell' },
  { element: 'th', className: 'header' },
];

/**
 * The selectors sharing the `display: block` declaration inside the mobile query.
 *
 * Comments are stripped first — this file's own prose says `display: block` several times,
 * and a checker that matched its own explanation would be the sort of test this suite keeps
 * warning about.
 */
function resetSelectors(): string[] {
  const css = CSS.replace(/\/\*[\s\S]*?\*\//g, '');

  const start = css.indexOf(MOBILE_QUERY);
  expect(start, `${MOBILE_QUERY} not found — the collapse breakpoint moved`).toBeGreaterThan(-1);

  // Step past the media query's own opening brace, or the first `{` the scan finds is that
  // one and every selector list after it reads as the query itself.
  const body = css.slice(css.indexOf('{', start) + 1);

  const rule = /([^{}]+)\{\s*display:\s*block;\s*\}/.exec(body);
  expect(rule, 'no `display: block` rule inside the mobile query').not.toBeNull();

  const selectors = (rule as RegExpExecArray)[1] ?? '';
  return selectors
    .split(',')
    .map((s) => s.trim())
    .filter((s) => s.startsWith('.'));
}

describe('the mobile value-card collapse', () => {
  it.each(BOX_CHAIN)(
    'resets <$element> out of table layout via .$className',
    ({ element, className }) => {
      // Both halves matter: the stylesheet must reset the class, and the component must put
      // that class on the element. Either one alone is a rule that applies to nothing.
      expect(resetSelectors()).toContain(`.${className}`);
      expect(
        TSX,
        `<${element}> in Table.tsx does not carry styles.${className}`,
      ).toMatch(new RegExp(`<${element}[^>]*styles\\.${className}\\b`, 's'));
    },
  );

  it('resets the whole chain and not merely some of it', () => {
    // The failure mode is partial: resetting rows while leaving `tbody` alone reads as done
    // and silently keeps the table formatting context that sizes them.
    const missing = BOX_CHAIN.filter((e) => !resetSelectors().includes(`.${e.className}`));
    expect(missing.map((e) => e.element)).toEqual([]);
  });
});
