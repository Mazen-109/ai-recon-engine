/**
 * T013 — the Table primitive: the dense hairline register at desktop, the specimen card
 * below 640px.
 *
 * This is where the work happens on every screen this product will grow, so two decisions
 * are worth stating before the code.
 *
 * ## Why the collapse restates ARIA roles
 *
 * Below 640px the stylesheet sets `display: block` on the table, its rows and its cells to
 * lay them out as cards (R8, FR-012 — no horizontal page scroll at mobile widths). That is
 * the standard technique and it has one well-known cost: changing a `<table>`'s `display`
 * **removes its table semantics from the accessibility tree**, so a screen-reader user on a
 * phone loses the header-to-value association the sighted user just gained in the card.
 *
 * Restating `role="table" | "rowgroup" | "row" | "columnheader" | "cell"` costs nothing at
 * desktop, where the roles are the implicit ones anyway, and is what keeps the two
 * presentations equivalent. `contracts/component-states.md` requires headers to stay
 * associated with values in card form, and this is the mechanism.
 *
 * The visible label in the card comes from `content: attr(data-header)` — a *second* copy
 * for the eye. The association the assistive technology follows is still the real
 * `<th scope="col">`, not the generated text, which is why the header text is passed as a
 * string rather than as arbitrary nodes.
 *
 * ## Why long values wrap instead of truncating
 *
 * `design/design-brief.md` §5 sets the ranges: a 253-character FQDN, a full IPv6 address, a
 * 64-character hash. `component-states.md` allows a value to wrap **or** to truncate on the
 * character, and forbids the middle ellipsis that hides which characters were removed — a
 * domain missing its middle is a different domain, and on this product that is a security
 * defect wearing a typographic costume. Wrapping is the option that hides nothing at all,
 * so it is the default; `technical` columns break on the character to do it.
 *
 * ## Density
 *
 * Nothing here reads the density preference. Row height, padding and label size are custom
 * properties re-pointed by one root attribute, so switching density recomposes a table of
 * 2,000 rows in a single style recalculation with no React involvement (R10).
 */

import type { JSX, ReactNode } from 'react';

import { Skeleton } from './Skeleton';
import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './Table.module.css';

export interface Column<Row> {
  /** Stable key for React, and the `data-*` hook a test can target. */
  key: string;
  /** Plain text: it is both the `<th>` and the card's generated label. */
  header: string;
  render: (row: Row) => ReactNode;
  /**
   * The card's monumental value — the one field a reader identifies the row by. At most
   * one column per table, per `design-brief.md` §3: a screen that is all monumental is an
   * art piece.
   */
  monumental?: boolean;
  /** A domain, address, hash or timestamp: breaks on the character rather than the word. */
  technical?: boolean;
}

export interface TableProps<Row> {
  /**
   * Names the table for assistive technology. Rendered as a real `<caption>` and hidden
   * visually by default — the section heading above it is usually the visible name, and
   * two identical headings read as a bug.
   */
  caption: string;
  showCaption?: boolean;
  columns: Column<Row>[];
  rows: Row[];
  rowKey: (row: Row) => string;
  /** Selected rows carry `aria-selected` and a heavy leading rule, not a tint. */
  isSelected?: (row: Row) => boolean;
  /** A row with an action in flight — being revoked, being archived. */
  isBusy?: (row: Row) => boolean;
  /**
   * Makes rows focusable and activatable by Enter or Space. Prefer a real control inside a
   * cell where one fits; this exists for the collections where the whole row is the target.
   */
  onRowActivate?: (row: Row) => void;
  /** Whole-table loading: renders skeleton rows that reserve the real row height. */
  loading?: boolean;
  loadingRows?: number;
  /** Rendered in place of the body when there are no rows. */
  empty?: ReactNode;
  /**
   * `data-*` values stamped on the `<tr>`, keyed without the prefix: `{ status: 'archived' }`
   * becomes `data-status="archived"`.
   *
   * Added at T032–T034, for the three collections this primitive replaced. Each was a `<ul>`
   * whose `<li>` carried a domain attribute — `data-status` on a project, `data-current` on a
   * session, `data-outcome` on an audit entry — and the tasks that adopted `Table` required
   * those hooks to survive the change. They are the seam an end-to-end check reaches for
   * when the visible text is a `StatusPill`'s label that a future rewording will move.
   *
   * Deliberately narrow: values only, no arbitrary props, and nothing that could set an
   * ARIA attribute or an event handler on a row this component is responsible for. An
   * `undefined` value omits the attribute rather than writing the string "undefined".
   */
  rowData?: (row: Row) => Record<string, string | undefined>;
  /** Styleguide only — pins a row's pseudo-class state. See `lib/ui.ts`. */
  rowDemoState?: (row: Row) => DemoState | undefined;
  className?: string;
}

/**
 * `{ status: 'archived' }` → `{ 'data-status': 'archived' }`.
 *
 * Every key is `data-` prefixed, so this can never reach `role`, `className`, an ARIA
 * attribute or a handler. The two it *could* collide with are `data-selected` and
 * `data-demo-state`, which the row sets itself — and the result is spread **before** those,
 * so the component's own value wins. `data-selected` drives the selected row's heavy
 * leading rule, and a caller able to set it could draw a selection the model does not have.
 */
function toDataAttributes(
  values: Record<string, string | undefined> | undefined,
): Record<string, string> {
  if (values === undefined) return {};
  return Object.fromEntries(
    Object.entries(values)
      .filter(([, value]) => value !== undefined)
      .map(([key, value]) => [`data-${key}`, value as string]),
  );
}

export function Table<Row>({
  caption,
  showCaption = false,
  columns,
  rows,
  rowKey,
  isSelected,
  isBusy,
  onRowActivate,
  loading = false,
  loadingRows = 3,
  empty,
  rowData,
  rowDemoState,
  className,
}: TableProps<Row>): JSX.Element {
  const activatable = onRowActivate !== undefined;

  if (!loading && rows.length === 0 && empty !== undefined) {
    return <>{empty}</>;
  }

  return (
    <table role="table" className={cx(styles.table, className)} aria-busy={loading || undefined}>
      <caption className={showCaption ? styles.caption : 'sr-only'}>{caption}</caption>

      <thead role="rowgroup" className={styles.head}>
        <tr role="row">
          {columns.map((column) => (
            <th
              key={column.key}
              role="columnheader"
              scope="col"
              className={cx(styles.header, column.monumental === true ? styles.monumental : undefined)}
            >
              {column.header}
            </th>
          ))}
        </tr>
      </thead>

      <tbody role="rowgroup" className={styles.body}>
        {loading
          ? Array.from({ length: Math.max(1, loadingRows) }, (_unused, index) => (
              <tr role="row" key={`loading-${String(index)}`} className={styles.row}>
                {columns.map((column, columnIndex) => (
                  <td role="cell" key={column.key} className={styles.cell} data-header={column.header}>
                    {/* Announced once for the whole table, not once per placeholder bar. */}
                    <Skeleton
                      lines={1}
                      {...(index === 0 && columnIndex === 0 ? { label: 'Loading rows' } : {})}
                    />
                  </td>
                ))}
              </tr>
            ))
          : rows.map((row) => {
              const selected = isSelected?.(row) ?? false;
              const busy = isBusy?.(row) ?? false;

              return (
                <tr
                  role="row"
                  key={rowKey(row)}
                  {...toDataAttributes(rowData?.(row))}
                  className={cx(styles.row, activatable ? styles.activatable : undefined)}
                  aria-selected={isSelected !== undefined ? selected : undefined}
                  aria-busy={busy || undefined}
                  data-selected={selected || undefined}
                  data-demo-state={rowDemoState?.(row)}
                  tabIndex={activatable ? 0 : undefined}
                  onClick={activatable ? () => { onRowActivate(row); } : undefined}
                  onKeyDown={
                    activatable
                      ? (event) => {
                          // Enter and Space both activate, matching a button. Space is
                          // prevented from scrolling the page out from under the row.
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault();
                            onRowActivate(row);
                          }
                        }
                      : undefined
                  }
                >
                  {columns.map((column) => (
                    <td
                      role="cell"
                      key={column.key}
                      className={cx(
                        styles.cell,
                        column.monumental === true ? styles.monumental : undefined,
                        column.technical === true ? styles.technical : undefined,
                      )}
                      data-header={column.header}
                      data-column={column.key}
                    >
                      {column.render(row)}
                    </td>
                  ))}
                </tr>
              );
            })}
      </tbody>
    </table>
  );
}
