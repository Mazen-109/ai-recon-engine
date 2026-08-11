/**
 * T059 — "is this the narrow breakpoint", for the one case CSS cannot answer.
 *
 * ## Why this exists when every other breakpoint in the product is pure CSS
 *
 * `Table` collapses to cards, `AccountMenu` becomes a sheet, and the masthead reflows —
 * all in a media query, all with the same DOM restyled. That is the right shape whenever
 * the two presentations are the same elements in different clothes, and it stays the
 * default here.
 *
 * FR-020 asks for something else: the target list's small-screen presentation is the
 * **value card** (`ValueCard`), which is an `<article>` with a `<dl>` inside it, not a
 * `<tr>` re-displayed as a block. Two different element trees cannot be one DOM, so
 * something has to choose. The alternatives were:
 *
 * - **Render both, hide one with `display: none`.** No JavaScript, and it is what a
 *   stylesheet-first instinct reaches for. Rejected because of what it does to
 *   verification rather than to performance: jsdom applies no CSS, so every test and the
 *   whole axe sweep would see *both* presentations at once — duplicated headings, two
 *   sort controls, two of every row. The environment that is supposed to catch mistakes
 *   would be the one environment where the page is wrong.
 * - **This.** One presentation is mounted, the other does not exist, and a test can put
 *   the page in either state deliberately.
 *
 * ## The guard is not defensive dressing
 *
 * jsdom implements no `matchMedia` at all. Without the check this would throw in every
 * test that mounts the list, and the honest default when the question cannot be asked is
 * the wide presentation: it is the one that carries the full table semantics, so a
 * narrow-screen user who somehow reached it loses layout, while the reverse loses columns.
 * `services/preferences.ts` guards the same call for the same reason.
 *
 * ## If you are driving this in a devtools-emulated viewport, it will look broken
 *
 * Verified 2026-08-12 against the running app: resizing the viewport through CDP device
 * emulation changes what `matchMedia(...).matches` *reports* and fires **neither** a
 * `change` on the media query list nor a `resize` on the window. The page re-lays-out and
 * this hook is told nothing, so the previous presentation stays mounted and looks like a
 * bug in the switch. Reloading at the target width shows the correct one, which is the
 * path a phone user takes anyway; a real browser window resize fires `change` normally.
 * Recorded here because the obvious "fix" — adding a `resize` listener — buys nothing, and
 * someone will otherwise add it while chasing this.
 */

import { useEffect, useState } from 'react';

/**
 * The collapse breakpoint, spelled exactly as `Table.module.css` spells it.
 *
 * `tests/target-list.test.tsx` reads that stylesheet and fails if the two disagree — a
 * number duplicated across a language boundary is one that drifts silently, and the
 * symptom would be a band of widths where the table renders and its own collapse rules
 * have already fired.
 */
export const NARROW_QUERY = '(max-width: 639.98px)';

export function useNarrow(query: string = NARROW_QUERY): boolean {
  const [narrow, setNarrow] = useState(false);

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;

    const list = window.matchMedia(query);
    setNarrow(list.matches);

    const onChange = (event: MediaQueryListEvent): void => {
      setNarrow(event.matches);
    };
    list.addEventListener('change', onChange);
    return () => {
      list.removeEventListener('change', onChange);
    };
  }, [query]);

  return narrow;
}
