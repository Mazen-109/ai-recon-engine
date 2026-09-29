/**
 * T047 — the sortable column, against `specs/003-target-management/contracts/
 * component-states.md` Pattern 1.
 *
 * Its own file rather than more of `primitives.test.tsx` for the reason the contract gives
 * for settling the pattern before any screen consumes it: this is one of the two affordances
 * Spec 002's handoff deferred, and it is reviewed as a pattern. A pattern reviewed inside a
 * 1,100-line file about eleven other components is reviewed by nobody.
 *
 * Same house rules as the rest of the suite: roles, names, keyboard and ARIA wiring only.
 * **Nothing here reads a class name or a colour.** jsdom implements no layout and no paint,
 * so a test that asserted the muted indicator were muted would be asserting the empty string.
 * `contrast.test.ts` measures those two tokens, and the `/_styleguide` review looks at them.
 */

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import type { JSX } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Table } from '../src/components/Table';
import type { Column, SortState } from '../src/components/Table';

interface Row {
  id: string;
  value: string;
  created: string;
}

/**
 * Two rows share a `created` value. That pair is the whole point of the fixture — see the
 * stability test at the foot of the file.
 */
const ROWS: Row[] = [
  { id: 'r1', value: 'app.example.com', created: '2026-08-01' },
  { id: 'r2', value: 'api.example.com', created: '2026-08-01' },
  { id: 'r3', value: 'mail.example.com', created: '2026-08-02' },
];

const COLUMNS: Column<Row>[] = [
  { key: 'value', header: 'Value', render: (row) => row.value, technical: true, sortable: true },
  { key: 'created', header: 'Created', render: (row) => row.created, sortable: true },
  { key: 'status', header: 'Status', render: () => 'Active' },
];

/**
 * The caller, in miniature.
 *
 * `Table` is controlled: it asks for a sort and renders whatever comes back. Every test
 * below that involves a click needs something to hold that state, and it must be the same
 * shape as the real one — a single `SortState`, not a map — or "one column at a time" would
 * be a property of the harness rather than of the component.
 */
function SortableTable({
  initial,
  rows = ROWS,
  loading = false,
  onSort,
}: {
  initial?: SortState;
  rows?: Row[];
  loading?: boolean;
  onSort?: (next: SortState) => void;
}): JSX.Element {
  const [sort, setSort] = useState<SortState | undefined>(initial);

  return (
    <Table
      caption="Targets"
      columns={COLUMNS}
      rows={rows}
      rowKey={(row) => row.id}
      loading={loading}
      {...(sort !== undefined ? { sort } : {})}
      onSortChange={(next) => {
        onSort?.(next);
        setSort(next);
      }}
    />
  );
}

function header(name: string): HTMLElement {
  return screen.getByRole('columnheader', { name });
}

/* ------------------------------------------------------------------ *
 * The three states.
 * ------------------------------------------------------------------ */

describe('the sortable column’s three states', () => {
  it('marks a sortable column that is not sorted as sortable rather than as absent', () => {
    // `none` rather than no attribute at all. Both are permitted by the contract's table and
    // they are not equally useful: an omitted `aria-sort` leaves a screen-reader user no way
    // to tell a sortable column from a fixed one until they have operated it.
    render(<SortableTable />);

    expect(header('Value')).toHaveAttribute('aria-sort', 'none');
    expect(header('Created')).toHaveAttribute('aria-sort', 'none');
  });

  it('carries the direction on the sorted column', async () => {
    render(<SortableTable />);

    await userEvent.click(within(header('Value')).getByRole('button'));
    expect(header('Value')).toHaveAttribute('aria-sort', 'ascending');

    await userEvent.click(within(header('Value')).getByRole('button'));
    expect(header('Value')).toHaveAttribute('aria-sort', 'descending');
  });

  it('leaves an unsortable column with no sort state and no control', () => {
    // The contract's fourth row: an unsortable column renders plain text. A `<th>` carrying
    // `aria-sort` that nothing can change is a promise the table does not keep.
    render(<SortableTable />);

    const status = header('Status');
    expect(status).not.toHaveAttribute('aria-sort');
    expect(within(status).queryByRole('button')).toBeNull();
  });

  it('renders the indicator in every state, including the unsorted one', () => {
    // "Present, not hidden." A control revealed on hover is undiscoverable by keyboard and
    // by touch, which is most of this product's accessibility surface and all of its phone
    // one. jsdom cannot tell muted from full contrast, but it can tell present from absent,
    // and absent is the failure this rules out.
    render(<SortableTable initial={{ key: 'value', direction: 'ascending' }} />);

    for (const name of ['Value', 'Created']) {
      const control = within(header(name)).getByRole('button');
      expect(control.querySelector('svg')).not.toBeNull();
    }
  });

  it('puts the control inside the header cell rather than on it', () => {
    // The structural rule the contract opens with. A click handler on the `<th>` gets no
    // focus, no keyboard activation and no announcement; all three come free with a button,
    // and none of them can be added back convincingly.
    render(<SortableTable />);

    const control = within(header('Value')).getByRole('button');
    expect(control.closest('th')).toBe(header('Value'));
    expect(control).toHaveAttribute('type', 'button');
  });

  it('names the column and nothing more, because every cell is announced against that name', () => {
    // Found while building: a "Sort by Value" button label is better copy in isolation and
    // wrong here. The `<th>`'s text content is the header a screen reader reads out with
    // each of the column's cells, so the instruction would follow the value into all 500
    // rows of a real list.
    render(<SortableTable />);

    expect(header('Value')).toHaveAccessibleName('Value');
    expect(within(header('Value')).getByRole('button')).toHaveAccessibleName('Value');
  });
});

/* ------------------------------------------------------------------ *
 * The cycle.
 * ------------------------------------------------------------------ */

describe('the sort cycle', () => {
  it('starts a fresh column ascending', async () => {
    const onSort = vi.fn();
    render(<SortableTable onSort={onSort} />);

    await userEvent.click(within(header('Created')).getByRole('button'));

    expect(onSort).toHaveBeenCalledWith({ key: 'created', direction: 'ascending' });
  });

  it('cycles ascending ↔ descending and never back to unsorted', async () => {
    // Three clicks, not two. The failure this catches is the familiar three-way cycle that
    // returns to "no sort" — which on a cursor-paginated collection is not a neutral state
    // at all, it is whatever order the query happens to return, and the user has to pass
    // through it to get back to the sort they wanted.
    const onSort = vi.fn();
    render(<SortableTable onSort={onSort} />);

    const control = within(header('Value')).getByRole('button');
    await userEvent.click(control);
    await userEvent.click(control);
    await userEvent.click(control);

    expect(onSort.mock.calls.map((call: unknown[]) => (call[0] as SortState).direction)).toEqual([
      'ascending',
      'descending',
      'ascending',
    ]);
    expect(header('Value')).toHaveAttribute('aria-sort', 'ascending');
  });

  it('sorts one column at a time, clearing the column that held it', async () => {
    render(<SortableTable initial={{ key: 'value', direction: 'descending' }} />);

    await userEvent.click(within(header('Created')).getByRole('button'));

    expect(header('Created')).toHaveAttribute('aria-sort', 'ascending');
    expect(header('Value')).toHaveAttribute('aria-sort', 'none');
  });

  it('cannot represent two sorted columns at once', () => {
    // Not a behaviour test — a shape test. `sort` is one `SortState`, so a second sorted
    // column is unstateable rather than merely untested. The test above proves the rule
    // holds; this one records why it cannot stop holding.
    const sorts: SortState[] = [
      { key: 'value', direction: 'ascending' },
      { key: 'created', direction: 'descending' },
    ];
    const [first, second] = sorts;

    render(
      <Table
        caption="Targets"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(row) => row.id}
        sort={second as SortState}
        onSortChange={() => undefined}
      />,
    );

    expect(header('Created')).toHaveAttribute('aria-sort', 'descending');
    expect(header('Value')).toHaveAttribute('aria-sort', 'none');
    expect((first as SortState).key).not.toBe((second as SortState).key);
  });

  it('does not offer a control when nothing is listening', () => {
    // A sortable column with no `onSortChange` would render a button whose press does
    // nothing — the dead affordance the same contract removes the spent pager to avoid.
    render(<Table caption="Targets" columns={COLUMNS} rows={ROWS} rowKey={(row) => row.id} />);

    expect(screen.queryAllByRole('button')).toHaveLength(0);
    expect(header('Value')).not.toHaveAttribute('aria-sort');
  });

  it('is disabled while the whole table is loading', async () => {
    // The one moment the control has nothing coherent to ask for: the rows it would reorder
    // are not on screen yet.
    const onSort = vi.fn();
    render(<SortableTable loading onSort={onSort} />);

    const control = within(header('Value')).getByRole('button');
    expect(control).toBeDisabled();

    await userEvent.click(control);
    expect(onSort).not.toHaveBeenCalled();
  });
});

/* ------------------------------------------------------------------ *
 * Announcement.
 * ------------------------------------------------------------------ */

describe('the announcement', () => {
  it('speaks the column and the direction, not just the column', async () => {
    render(<SortableTable />);

    await userEvent.click(within(header('Value')).getByRole('button'));
    expect(screen.getByRole('status')).toHaveTextContent('Sorted by Value, ascending.');

    await userEvent.click(within(header('Value')).getByRole('button'));
    expect(screen.getByRole('status')).toHaveTextContent('Sorted by Value, descending.');
  });

  it('registers the live region before it has anything to say', () => {
    // The region is rendered from the first paint, empty. Inserting a live region at the
    // same moment its text appears announces nothing in most screen readers — the change
    // has to happen inside a region the AT was already watching. This is the assertion that
    // fails if someone "tidies" the empty paragraph away behind the sort state.
    render(<SortableTable />);

    expect(screen.getByRole('status')).toBeEmptyDOMElement();
  });

  it('says nothing at all when no column sorts', () => {
    // No sortable column, no region: a table of fixed columns should not ship a live region
    // that can never speak.
    render(
      <Table
        caption="Targets"
        columns={COLUMNS.map(({ sortable: _unused, ...rest }) => rest)}
        rows={ROWS}
        rowKey={(row) => row.id}
        onSortChange={() => undefined}
      />,
    );

    expect(screen.queryByRole('status')).toBeNull();
  });

  it('keeps the table’s name out of the announcement, and the announcement out of the name', () => {
    // The caption is the table's accessible name. The live region was very nearly put inside
    // it — a `<caption>` takes flow content and it is the one element that is legal *inside*
    // a `<table>` — which would have renamed the collection to "Targets Sorted by Value,
    // ascending" every time it was reordered.
    render(<SortableTable initial={{ key: 'value', direction: 'ascending' }} />);

    const table = screen.getByRole('table');
    expect(table).toHaveAccessibleName('Targets');
    expect(within(table).queryByRole('status')).toBeNull();
  });
});

/* ------------------------------------------------------------------ *
 * Stability.
 * ------------------------------------------------------------------ */

describe('order', () => {
  it('renders the rows it was given, in the order it was given them', async () => {
    // This is the contract's "stable for equal values", asserted where it can actually be
    // enforced. `r1` and `r2` share a `created` value; the tiebreak that separates them is
    // `id`, and it lives in the query that also cuts the cursor (T053). A component that
    // re-sorted here would break that tie with whatever `Array.prototype.sort` did to the
    // rows it happened to hold — a *different* order from the one the next page was cut
    // against, so a row at the boundary would arrive twice or not at all, and FR-017's
    // guarantee would be gone with every test still green.
    //
    // So the property is: sorting changes what the component *asks for*, never what it
    // renders. Nothing moves until the caller comes back with new rows.
    render(<SortableTable />);

    const order = (): string[] =>
      screen
        .getAllByRole('row')
        .slice(1)
        .map((row) => within(row).getAllByRole('cell')[0]?.textContent ?? '');

    const before = order();
    expect(before).toEqual(['app.example.com', 'api.example.com', 'mail.example.com']);

    await userEvent.click(within(header('Created')).getByRole('button'));

    expect(order()).toEqual(before);
  });
});
