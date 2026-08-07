/**
 * The ValueCard primitive — the standalone half of a pattern that shipped half-built.
 *
 * ## What was missing
 *
 * `contracts/component-states.md` contracts the value card as two things: *"The table's
 * collapse target below 640px, **and** the standalone unit for a single asset."* Only the
 * first half was built, inside `Table.module.css`'s `≤639.98px` media query. There was no
 * component you could render for one asset at any width.
 *
 * `design/handoff-note.md` lists this as item 4 and is blunt about its status: a defect in
 * Spec 002's own delivery rather than a deferral, because *"the contract names them and the
 * code does not contain them"*. A finding-detail screen wants the half that was never built.
 *
 * ## It takes the table's own `Column<Row>`, and that is the whole design
 *
 * The contract requires the card to carry *"the same fields as its table row, in the FR-010
 * priority order"*. The obvious implementation is a second list of fields written out here,
 * kept in step with the table's by whoever remembers — which is the arrangement that had
 * `.filterOption` and `.stop` carrying a comment asking two files to stay identical while the
 * third quietly kept the bug.
 *
 * So this takes the **same `Column<Row>[]` array the table takes**. Not the same shape: the
 * same array. Field set, field order, header text, which column is monumental, which is
 * technical — one object, passed to both. "Priority survives the collapse" stops being a
 * property somebody maintains and becomes one that cannot be false.
 *
 * ## Why it is a `<dl>` and not a table row displayed as blocks
 *
 * `Table`'s card is real `<tr>`/`<td>` re-displayed as blocks, which strips the table
 * semantics — the reason that file restates every ARIA role. None of that applies here:
 * there is no table to preserve, and one asset's label/value pairs are exactly what a
 * description list is for. The header-to-value association comes from real `<dt>`/`<dd>`
 * pairing rather than from `content: attr(data-header)`, which is a copy for the eye only.
 *
 * The card names itself with `aria-labelledby` pointing at the monumental value — the field
 * the contract calls the one a reader identifies the row by. A card announced as "article"
 * and nothing else is a card a screen-reader user has to enter before knowing what it is.
 *
 * ## Selection does *not* mirror `Table`, and that is not a choice
 *
 * The row marks itself with `aria-selected`, which is valid on `role="row"`. This card is an
 * `<article>`, and `aria-selected` is not allowed there — axe reports `aria-allowed-attr`
 * against it, so the state was announced to nobody while looking correct in the source. It
 * shipped that way because the attribute was carried over from the row this pattern collapses
 * from, which is the one place a reviewer is least likely to question it.
 *
 * `aria-current` is the global attribute that says "this one, among a set" and is valid on any
 * element. The visual treatment is unchanged and still hangs off `data-selected`.
 *
 * Worth knowing *why* no gate caught it: `a11y.test.tsx` ran axe over nine production screens
 * and no production screen renders this yet, so a primitive built ahead of its caller sat
 * outside the sweep entirely — and stayed outside for exactly as long as it went unused, which
 * is when nobody is looking at it. `/_styleguide` is the tenth surface now, added in the same
 * change. Restoring `aria-selected` here fails it with `aria-allowed-attr (critical)` on
 * `sg-card-selected`, which is the check being real rather than merely present.
 *
 * ## Activation mirrors `Table`, deliberately
 *
 * `tabIndex={0}` plus Enter and Space, the same as an activatable row, because these are the
 * two presentations of one pattern and a card that responded to different keys than the row
 * it collapses from would be a worse inconsistency than the one being fixed. A `<button>`
 * wrapper was the alternative and is not available: a button may contain phrasing content
 * only, and this contains a description list.
 */

import type { JSX } from 'react';

import { Skeleton } from './Skeleton';
import type { Column } from './Table';
import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './ValueCard.module.css';

export interface ValueCardProps<Row> {
  /** Required: it is what ties the card to the value that names it. Unique on the page. */
  id: string;
  /**
   * The same array passed to `Table`. See the header — sharing the object is what keeps the
   * two presentations carrying the same fields in the same order.
   */
  columns: Column<Row>[];
  row: Row;
  /** Selected carries `aria-current`, a heavy leading rule and a weight change. */
  selected?: boolean;
  /** An action in flight on this card — being revoked, being archived. */
  busy?: boolean;
  /** Reserves the card's real dimensions while the asset loads. */
  loading?: boolean;
  /**
   * Makes the card focusable and activatable by Enter or Space. Prefer a real control
   * inside the card where one fits; this is for when the whole card is the target.
   */
  onActivate?: (row: Row) => void;
  /** Styleguide only — pins a pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
  className?: string | undefined;
}

export function ValueCard<Row>({
  id,
  columns,
  row,
  selected = false,
  busy = false,
  loading = false,
  onActivate,
  demoState,
  className,
}: ValueCardProps<Row>): JSX.Element {
  const activatable = onActivate !== undefined;

  // The first monumental column names the card. `Column` documents at most one per table —
  // "a screen that is all monumental is an art piece" — and taking the first rather than
  // asserting keeps a caller that ignores that from crashing a detail screen over a label.
  const subject = columns.find((column) => column.monumental === true);
  const subjectId = subject !== undefined ? `${id}-${subject.key}` : undefined;

  return (
    <article
      id={id}
      className={cx(styles.card, activatable ? styles.activatable : undefined, className)}
      // While loading there is no value to be named by, and pointing at an id that holds a
      // skeleton would name the card after a placeholder.
      aria-labelledby={subjectId !== undefined && !loading ? subjectId : undefined}
      // `aria-current`, not `aria-selected` — see the header. `data-selected` below is what
      // the stylesheet reads, deliberately kept separate so the ARIA attribute could be
      // corrected without a rule changing underneath it.
      aria-current={selected || undefined}
      aria-busy={busy || loading || undefined}
      data-selected={selected || undefined}
      data-demo-state={demoState}
      tabIndex={activatable ? 0 : undefined}
      onClick={activatable ? () => { onActivate(row); } : undefined}
      onKeyDown={
        activatable
          ? (event) => {
              // Enter and Space both activate, matching `Table`'s row and a button. Space
              // is prevented from scrolling the page out from under the card.
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                onActivate(row);
              }
            }
          : undefined
      }
    >
      <dl className={styles.fields}>
        {columns.map((column, index) => (
          <div key={column.key} className={styles.field} data-column={column.key}>
            <dt className={styles.header}>{column.header}</dt>
            <dd
              id={`${id}-${column.key}`}
              className={cx(
                styles.value,
                column.monumental === true ? styles.monumental : undefined,
                column.technical === true ? styles.technical : undefined,
              )}
            >
              {loading ? (
                <LoadingValue first={index === 0} monumental={column.monumental === true} />
              ) : (
                column.render(row)
              )}
            </dd>
          </div>
        ))}
      </dl>
    </article>
  );
}


/**
 * A placeholder that occupies the value's real line box.
 *
 * `contracts/component-states.md`: *"Loading states preserve layout. Skeletons occupy the
 * final dimensions. Content that appears and shoves the page is how a user clicks the wrong
 * row."* A default-height bar under a `--size-xl` subject leaves the loading card ~24px
 * shorter than the loaded one — measured on `/_styleguide` at 263px against 286.7px, which
 * is exactly the shove that rule forbids.
 *
 * The heights are written from the same tokens the values are set in, rather than as pixel
 * constants, so retuning the type scale moves the placeholder with it. That is the property
 * that matters: a hardcoded `28px` here would be correct today and silently wrong after the
 * next scale change, which is the failure mode a styleguide cannot catch because both boxes
 * would still look like boxes.
 *
 * ## What this reserves exactly, and what it cannot
 *
 * Measured against the loaded card in a 700px container: four of five fields match to
 * **0.0px**, and the card is 3px short overall. The residual is a `StatusPill`, which is
 * 22.5px against a 19.5px text line.
 *
 * Two things are unknowable before the value arrives — whether a field holds something
 * taller than text, and whether the subject wraps. The same card at 358px is 30px short
 * because that domain takes two lines there and one line at 700px. **A placeholder can
 * reserve a line box; it cannot reserve a line count.** `Table` has the same limit for the
 * same reason. Stated here rather than left for someone to rediscover as a bug.
 *
 * The label is announced once for the whole card, not once per placeholder bar.
 */
function LoadingValue({
  first,
  monumental,
}: {
  first: boolean;
  monumental: boolean;
}): JSX.Element {
  return (
    <Skeleton
      lines={1}
      height={
        monumental
          ? 'calc(var(--size-xl) * var(--leading-tight))'
          : 'calc(var(--size-sm) * var(--leading-normal))'
      }
      {...(first ? { label: 'Loading asset' } : {})}
    />
  );
}
