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
 *
 * ## Sorting — T046, and why this component does not sort
 *
 * `sort` and `onSortChange` are a **request**, not an implementation. The rows this renders
 * are whatever the caller passed, in the order the caller passed them, and that stays true
 * with a sort applied. The reason is FR-017: the backend orders by the sort key with `id` as
 * the tiebreak, and its cursor encodes that pair. A component that re-sorted client-side
 * would break ties by whatever `Array.prototype.sort` does with the rows it happens to hold,
 * which is a *different* order from the one the next page's cursor was cut against — so a
 * row at a tie boundary would appear twice or not at all. One sorter, in the place that owns
 * the cursor.
 */

import type { JSX, ReactNode } from 'react';

import { IconSortAscending, IconSortDescending, IconSortNone } from './icons';
import { Skeleton } from './Skeleton';
import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './Table.module.css';

/** The two values `aria-sort` takes when a column is sorted, spelled its way. */
export type SortDirection = 'ascending' | 'descending';

/**
 * Which column is sorted, and how.
 *
 * One object, not a map keyed by column: "only one column is sorted at a time" is then a
 * thing the type cannot express a violation of, rather than a rule someone has to remember
 * to enforce when adding the second sortable column.
 */
export interface SortState {
  key: string;
  direction: SortDirection;
}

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
  /**
   * Renders the sort control in this column's header.
   *
   * Ignored without `onSortChange` — a sortable column with nothing listening would render a
   * button that does nothing, and the same contract that says a spent pager is *removed*
   * rather than disabled says why: a dead affordance is one the user keeps returning to.
   */
  sortable?: boolean;
  /** Styleguide only — pins the sort control's pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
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
  /** The column currently sorted, and its direction. Absent means no column is sorted. */
  sort?: SortState;
  /**
   * Asked for a new sort. The caller re-queries and passes the result back as `rows` and
   * `sort`; nothing here changes until it does.
   */
  onSortChange?: (next: SortState) => void;
  className?: string;
}

/**
 * The cycle: ascending → descending → ascending, and a fresh column starts ascending.
 *
 * Never back to unsorted. A three-way cycle makes a user pass through a state they did not
 * ask for to reach the one they wanted, and "no sort" on a paginated collection is not even
 * a neutral state — it is whatever order the query happens to return.
 */
function nextSort(key: string, current: SortState | undefined): SortState {
  if (current?.key !== key) return { key, direction: 'ascending' };
  return { key, direction: current.direction === 'ascending' ? 'descending' : 'ascending' };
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
  sort,
  onSortChange,
  className,
}: TableProps<Row>): JSX.Element {
  const activatable = onRowActivate !== undefined;
  const sortable = onSortChange !== undefined;
  const anySortable = sortable && columns.some((column) => column.sortable === true);
  const sortedColumn = columns.find(
    (column) => column.sortable === true && column.key === sort?.key,
  );
  // Empty until a column sorts — and empty is a value here, not an absence. See the region
  // itself, at the foot of the component.
  const announcement =
    sort === undefined || sortedColumn === undefined
      ? ''
      : `Sorted by ${sortedColumn.header}, ${sort.direction}.`;

  if (!loading && rows.length === 0 && empty !== undefined) {
    return <>{empty}</>;
  }

  return (
    <>
      <table role="table" className={cx(styles.table, className)} aria-busy={loading || undefined}>
        {/* The caption is the table's accessible name, so nothing else may live in it — the
         * sort announcement below is a sibling of the table for exactly that reason. Put it
         * here and every screen reader would call the table "Specimen assets Sorted by Asset,
         * ascending", renaming the collection each time it was reordered. */}
        <caption className={showCaption ? styles.caption : 'sr-only'}>{caption}</caption>

        <thead
          role="rowgroup"
          className={cx(styles.head, anySortable ? styles.headSortable : undefined)}
        >
          <tr role="row" className={styles.headRow}>
            {columns.map((column) => {
              const columnSortable = sortable && column.sortable === true;
              const active = columnSortable && sort?.key === column.key;

              // `aria-sort` is valid on a header cell and on nothing else, which is why it
              // sits on the cell rather than on the button that changes it. `none` on the
              // sortable-but-unsorted columns rather than nothing at all: it is what tells a
              // screen-reader user the column sorts, before they have operated it.
              return (
                <th
                  key={column.key}
                  role="columnheader"
                  scope="col"
                  // `active` narrows `sort` to a `SortState` on its own: it is an alias for a
                  // condition that includes `sort?.key === column.key`, so no assertion is
                  // needed here or below — and adding one back is an eslint error, which is
                  // the reminder that the narrowing is real rather than incidental.
                  aria-sort={!columnSortable ? undefined : active ? sort.direction : 'none'}
                  className={cx(
                    styles.header,
                    column.monumental === true ? styles.monumental : undefined,
                    columnSortable ? styles.sortableHeader : undefined,
                  )}
                >
                  {columnSortable ? (
                    <button
                      type="button"
                      className={styles.sort}
                      /* Sorting mid-load would re-cut the cursor against rows that are not
                       * on screen yet. The whole-table busy state is the one moment the
                       * control has nothing coherent to ask for. */
                      disabled={loading}
                      data-demo-state={column.demoState}
                      onClick={() => {
                        onSortChange(nextSort(column.key, sort));
                      }}
                    >
                      {/* The button's label is the header text and nothing else. A "Sort by
                       * Asset" name reads well in isolation and is wrong here: the `<th>`'s
                       * text content is what every cell in the column is announced against,
                       * so the phrasing would follow the value into all 500 rows. */}
                      {column.header}
                      {/* Muted versus full contrast is drawn from the `<th>`'s `aria-sort`,
                       * not from a second class this file would have to keep in step with
                       * it. The state the assistive technology reads and the state the eye
                       * reads are then the same attribute, and cannot disagree. */}
                      <span className={styles.indicator}>
                        {!active ? (
                          <IconSortNone />
                        ) : sort.direction === 'ascending' ? (
                          <IconSortAscending />
                        ) : (
                          <IconSortDescending />
                        )}
                      </span>
                    </button>
                  ) : (
                    column.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>

        <tbody role="rowgroup" className={styles.body}>
          {loading
            ? Array.from({ length: Math.max(1, loadingRows) }, (_unused, index) => (
                <tr role="row" key={`loading-${String(index)}`} className={styles.row}>
                  {columns.map((column, columnIndex) => (
                    <td
                      role="cell"
                      key={column.key}
                      className={styles.cell}
                      data-header={column.header}
                    >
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

      {/* The change of order, spoken. `aria-sort` is read when a screen-reader user *visits*
       * the column header, which is not where they are standing when they press the button —
       * without this the indicator is the whole signal, and a visual-only cue for state is
       * what Spec 002's contract forbids.
       *
       * Rendered whenever the table sorts rather than only once sorted, so the region is
       * registered before its text changes. A live region inserted at the same moment its
       * content appears is announced by roughly no screen reader. */}
      {anySortable ? (
        <p className="sr-only" role="status">
          {announcement}
        </p>
      ) : null}
    </>
  );
}
