/**
 * T011–T020 — the component primitives.
 *
 * ## Why this file exists when the task list did not ask for it
 *
 * Phase 2 lists no test task: the plan's reasoning is that the primitives are proved by the
 * nine screens adopting them in Phase 3, under the existing suite's queries. That is true of
 * the *styling*, and it is not true of the behaviour — a roving tabindex, an
 * `aria-describedby` assembled from three sources, and a table that restates its ARIA roles
 * so a `display: block` collapse cannot strip them are all things no page-level test would
 * notice breaking. Shipping them unmeasured would also drop coverage on `src/` from 94% to
 * 41%, below the constitution's floor, at the checkpoint that requires the suites green.
 *
 * ## What it asserts, and what it deliberately does not
 *
 * Behaviour and accessible structure only: roles, names, keyboard, aria wiring, and the
 * rules `contracts/component-states.md` states in prose. **No assertion here reads a class
 * name or a colour.** Vitest runs under jsdom, which implements no layout or paint, so a
 * test that checked a computed style would be measuring nothing — the same false-assurance
 * failure the a11y suite's contrast note records. Visual state is verified by
 * `contrast.test.ts` (computed ratios), `check-direction.mjs` (the direction's mechanical
 * rules), and the `/_styleguide` review gate.
 */

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import type { JSX } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Button } from '../src/components/Button';
import { Choice, ChoiceGroup } from '../src/components/Choice';
import { Field } from '../src/components/Field';
import { Filter } from '../src/components/Filter';
import { Notice } from '../src/components/Notice';
import { Readout } from '../src/components/Readout';
import { Skeleton } from '../src/components/Skeleton';
import { StatusPill } from '../src/components/StatusPill';
import type { StatusTone } from '../src/components/StatusPill';
import { Table } from '../src/components/Table';
import type { Column } from '../src/components/Table';
import { TabPanel, Tabs } from '../src/components/Tabs';
import { ValueCard } from '../src/components/ValueCard';
import { Wordmark } from '../src/components/Wordmark';

/* ------------------------------------------------------------------ *
 * Button
 * ------------------------------------------------------------------ */

describe('Button', () => {
  it('is a real button element, so getByRole keeps finding it', () => {
    render(<Button variant="primary">Create project</Button>);

    const button = screen.getByRole('button', { name: 'Create project' });
    expect(button.tagName).toBe('BUTTON');
  });

  it('defaults to type="button" so a button inside a form does not submit it', () => {
    render(<Button>Cancel</Button>);

    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveAttribute('type', 'button');
  });

  it('keeps an explicit type', () => {
    render(<Button type="submit">Sign in</Button>);

    expect(screen.getByRole('button', { name: 'Sign in' })).toHaveAttribute('type', 'submit');
  });

  it('keeps its label while loading, and marks itself busy and inert', () => {
    // The label is the assertion that matters: `ConfirmDelete` swaps its own text and
    // `a11y.test.tsx` reads the result, so a loading state that replaced children with a
    // spinner would break the flow this primitive exists to preserve.
    render(
      <Button variant="destructive" loading>
        Deleting…
      </Button>,
    );

    const button = screen.getByRole('button', { name: 'Deleting…' });
    expect(button).toHaveAttribute('aria-busy', 'true');
    expect(button).toBeDisabled();
  });

  it('does not fire while disabled', async () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Delete permanently
      </Button>,
    );

    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently' }));
    expect(onClick).not.toHaveBeenCalled();
  });

  it('is not busy when it is merely disabled', () => {
    render(<Button disabled>Create project</Button>);

    expect(screen.getByRole('button', { name: 'Create project' })).not.toHaveAttribute('aria-busy');
  });
});

/* ------------------------------------------------------------------ *
 * Field
 * ------------------------------------------------------------------ */

describe('Field', () => {
  it('pairs a real label with the input, so getByLabelText keeps matching', () => {
    render(<Field id="email" label="Email address" type="email" />);

    const input = screen.getByLabelText('Email address');
    expect(input.tagName).toBe('INPUT');
    expect(input).toHaveAttribute('id', 'email');
  });

  it('describes the input with its hint', () => {
    render(<Field id="project" label="Project name" hint="Groups one engagement." />);

    const input = screen.getByLabelText('Project name');
    const describedBy = input.getAttribute('aria-describedby') ?? '';
    expect(describedBy).toContain('project-hint');
    expect(document.getElementById('project-hint')).toHaveTextContent('Groups one engagement.');
  });

  it('announces an error, describes the input with it, and marks the input invalid', () => {
    render(<Field id="email" label="Email address" error="Enter a valid address." />);

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Enter a valid address.');

    const input = screen.getByLabelText('Email address');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input.getAttribute('aria-describedby') ?? '').toContain('email-error');
  });

  it('merges a caller-supplied aria-describedby rather than replacing it', () => {
    // `ConfirmDelete` supplies its own description. Dropping it would remove the sentence
    // explaining why the confirm button is unreachable.
    render(
      <Field
        id="confirm-name"
        label="Type the name to confirm"
        hint="The name must match exactly."
        error="Names do not match."
        aria-describedby="external-note"
      />,
    );

    const describedBy = screen.getByLabelText('Type the name to confirm').getAttribute('aria-describedby') ?? '';
    expect(describedBy.split(' ')).toEqual([
      'confirm-name-hint',
      'confirm-name-error',
      'external-note',
    ]);
  });

  it('is neither invalid nor described when it has no hint and no error', () => {
    render(<Field id="plain" label="Organization" />);

    const input = screen.getByLabelText('Organization');
    expect(input).not.toHaveAttribute('aria-describedby');
    expect(input).not.toHaveAttribute('aria-invalid');
  });

  it('forwards value and change handling untouched', async () => {
    function Harness(): JSX.Element {
      const [value, setValue] = useState('');
      return (
        <Field
          id="typed"
          label="Project name"
          value={value}
          onChange={(event) => { setValue(event.target.value); }}
        />
      );
    }
    render(<Harness />);

    await userEvent.type(screen.getByLabelText('Project name'), 'Northwind');
    expect(screen.getByLabelText('Project name')).toHaveValue('Northwind');
  });
});

/* ------------------------------------------------------------------ *
 * Choice — the checkbox / radio pattern.
 *
 * The three screens that hand-rolled this before it existed each passed their own page
 * tests, which is how three copies survived: a page test asks whether *this* screen works,
 * never whether the pattern has one implementation. These assertions are the ones that hold
 * the extraction in place — the platform semantics that make the control worth using, and
 * the 2026-08-06 target-size fix that had already been made twice and missed once.
 * ------------------------------------------------------------------ */

describe('Choice', () => {
  it('is a real checkbox with a real label, so getByRole keeps finding it', () => {
    render(<Choice id="subdomains" type="checkbox" label="Include subdomains" />);

    const input = screen.getByRole('checkbox', { name: 'Include subdomains' });
    expect(input.tagName).toBe('INPUT');
    expect(input).toHaveAttribute('id', 'subdomains');
  });

  it('renders a radio when asked for one', () => {
    render(<Choice id="domain" type="radio" name="kind" label="Domain" />);

    expect(screen.getByRole('radio', { name: 'Domain' })).toBeInTheDocument();
  });

  it('announces an error, describes the control with it, and marks it invalid', () => {
    render(
      <Choice
        id="authorized"
        type="checkbox"
        label="I am authorized to scan this target"
        error="Confirm authorization before adding a target."
      />,
    );

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Confirm authorization before adding a target.',
    );

    const input = screen.getByRole('checkbox');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input.getAttribute('aria-describedby') ?? '').toContain('authorized-error');
  });

  it('merges a caller-supplied aria-describedby rather than replacing it', () => {
    render(
      <Choice
        id="authorized"
        type="checkbox"
        label="I am authorized"
        error="Confirm authorization."
        aria-describedby="external-note"
      />,
    );

    const describedBy = screen.getByRole('checkbox').getAttribute('aria-describedby') ?? '';
    expect(describedBy.split(' ')).toEqual(['authorized-error', 'external-note']);
  });

  it('is neither invalid nor described when it has no error', () => {
    render(<Choice id="plain" type="checkbox" label="Include subdomains" />);

    const input = screen.getByRole('checkbox');
    expect(input).not.toHaveAttribute('aria-describedby');
    expect(input).not.toHaveAttribute('aria-invalid');
  });

  it('toggles on a click anywhere in the label, not only on the mark', async () => {
    // The label wraps the input, which is what extends the hit area across the word. A
    // version that lost the wrapping would still pass every query above and silently
    // shrink the target back to the 12px mark.
    render(<Choice id="subdomains" type="checkbox" label="Include subdomains" />);

    await userEvent.click(screen.getByText('Include subdomains'));
    expect(screen.getByRole('checkbox')).toBeChecked();
  });

  it('forwards disabled to the control', () => {
    render(<Choice id="range" type="checkbox" label="CIDR range" disabled />);

    expect(screen.getByRole('checkbox')).toBeDisabled();
  });
});

describe('ChoiceGroup', () => {
  const options = [
    { value: 'domain', label: 'Domain' },
    { value: 'address', label: 'IP address' },
    { value: 'range', label: 'CIDR range', disabled: true },
  ];

  function Harness({ initial = 'domain' }: { initial?: string | null }): JSX.Element {
    const [value, setValue] = useState<string | null>(initial);
    return (
      <ChoiceGroup
        id="kind"
        legend="Record type"
        name="kind"
        options={options}
        value={value}
        onChange={setValue}
      />
    );
  }

  it('is a group named by its legend', () => {
    render(<Harness />);

    expect(screen.getByRole('group', { name: 'Record type' })).toBeInTheDocument();
  });

  it('reports exactly one checked radio, which is what a group of toggles could not', () => {
    render(<Harness />);

    expect(screen.getByRole('radio', { name: 'Domain' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'IP address' })).not.toBeChecked();
    expect(screen.getByRole('radio', { name: 'CIDR range' })).not.toBeChecked();
  });

  it('shares one name across the options, which is what makes them one group', () => {
    render(<Harness />);

    for (const name of ['Domain', 'IP address', 'CIDR range']) {
      expect(screen.getByRole('radio', { name })).toHaveAttribute('name', 'kind');
    }
  });

  it('moves the selection on click and reports the new value', async () => {
    render(<Harness />);

    await userEvent.click(screen.getByRole('radio', { name: 'IP address' }));

    expect(screen.getByRole('radio', { name: 'IP address' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Domain' })).not.toBeChecked();
  });

  it('keeps focus on the stop the user operated', async () => {
    // The guarantee `InstrumentPanel` depends on: nothing here unmounts on change, so a
    // keyboard user adjusting a preference keeps their place. An implementation that
    // re-keyed or remounted the group would drop focus to <body> mid-interaction.
    render(<Harness />);

    const address = screen.getByRole('radio', { name: 'IP address' });
    await userEvent.click(address);

    expect(document.activeElement).toBe(address);
  });

  it('disables an individual option without disabling the group', () => {
    render(<Harness />);

    expect(screen.getByRole('radio', { name: 'CIDR range' })).toBeDisabled();
    expect(screen.getByRole('radio', { name: 'Domain' })).toBeEnabled();
  });

  it('disables every option when the group is disabled', () => {
    render(
      <ChoiceGroup
        id="kind"
        legend="Record type"
        name="kind"
        options={options}
        value="domain"
        onChange={vi.fn()}
        disabled
      />,
    );

    for (const name of ['Domain', 'IP address', 'CIDR range']) {
      expect(screen.getByRole('radio', { name })).toBeDisabled();
    }
  });

  it('accepts null as "nothing chosen yet"', () => {
    render(<Harness initial={null} />);

    for (const name of ['Domain', 'IP address', 'CIDR range']) {
      expect(screen.getByRole('radio', { name })).not.toBeChecked();
    }
  });

  it('describes the group with its hint and its error, and announces the error once', () => {
    render(
      <ChoiceGroup
        id="kind"
        legend="Record type"
        name="kind"
        options={options}
        value={null}
        onChange={vi.fn()}
        hint="Determines which validation runs."
        error="Choose a record type."
      />,
    );

    const group = screen.getByRole('group', { name: 'Record type' });
    expect(group.getAttribute('aria-describedby') ?? '').toBe('kind-hint kind-error');

    // Once for the group, not once per option — three radios each carrying the same
    // description would have a screen reader read the error three times.
    expect(screen.getAllByRole('alert')).toHaveLength(1);
    for (const name of ['Domain', 'IP address', 'CIDR range']) {
      expect(screen.getByRole('radio', { name })).not.toHaveAttribute('aria-describedby');
    }
  });

  it('marks every option invalid when the group is invalid', () => {
    render(
      <ChoiceGroup
        id="kind"
        legend="Record type"
        name="kind"
        options={options}
        value={null}
        onChange={vi.fn()}
        error="Choose a record type."
      />,
    );

    for (const name of ['Domain', 'IP address', 'CIDR range']) {
      expect(screen.getByRole('radio', { name })).toHaveAttribute('aria-invalid', 'true');
    }
  });

  it('gives each option a unique id derived from the group id', () => {
    // Two groups on one page is the normal case — `InstrumentPanel` renders exactly that —
    // and duplicate ids would break `aria-describedby` and label association silently.
    render(<Harness />);

    expect(screen.getByRole('radio', { name: 'Domain' })).toHaveAttribute('id', 'kind-domain');
    expect(screen.getByRole('radio', { name: 'IP address' })).toHaveAttribute('id', 'kind-address');
  });
});

/* ------------------------------------------------------------------ *
 * StatusPill and Notice — the non-colour cue (R7, FR-005)
 * ------------------------------------------------------------------ */

describe('StatusPill', () => {
  const tones: StatusTone[] = ['verified', 'pending', 'warning', 'danger', 'neutral', 'unavailable'];

  it.each(tones)('renders %s with a visible text label, not colour alone', (tone) => {
    render(<StatusPill tone={tone} label={`Label for ${tone}`} />);

    expect(screen.getByText(`Label for ${tone}`)).toBeInTheDocument();
  });

  it('carries a glyph that is hidden from assistive technology', () => {
    // The glyph reinforces the word for a sighted reader. Announcing it too would read the
    // same state twice.
    const { container } = render(<StatusPill tone="verified" label="Ownership proven" />);

    const glyph = container.querySelector('svg');
    expect(glyph).not.toBeNull();
    expect(glyph).toHaveAttribute('aria-hidden', 'true');
  });

  it('exposes its tone as a data hook without depending on colour to mean it', () => {
    render(<StatusPill tone="unavailable" label="Not available yet" />);

    expect(screen.getByText('Not available yet').parentElement).toHaveAttribute(
      'data-status',
      'unavailable',
    );
  });
});

describe('Notice', () => {
  it('is not a live region by default', () => {
    render(<Notice tone="info">Stored on this device only.</Notice>);

    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText('Stored on this device only.')).toBeInTheDocument();
  });

  it('announces assertively when the caller asks it to', () => {
    render(
      <Notice tone="error" alert title="We could not load your workspace">
        Try again.
      </Notice>,
    );

    expect(screen.getByRole('alert')).toHaveTextContent('We could not load your workspace');
  });
});

/* ------------------------------------------------------------------ *
 * Table
 * ------------------------------------------------------------------ */

interface Row {
  id: string;
  source: string;
  target: string;
  status: string;
}

const ROWS: Row[] = [
  { id: 'a', source: 'Manual entry', target: 'app.example.com', status: 'Ownership proven' },
  { id: 'b', source: 'Imported list', target: '198.51.100.0/16', status: 'Awaiting verification' },
];

const COLUMNS: Column<Row>[] = [
  { key: 'source', header: 'Source', render: (row) => row.source },
  { key: 'target', header: 'Asset', render: (row) => row.target, monumental: true, technical: true },
  { key: 'status', header: 'Status', render: (row) => row.status },
];

describe('Table', () => {
  it('restates the roles that a display change would otherwise strip', () => {
    // Below 640px the stylesheet sets `display: block` to lay rows out as cards, which
    // removes native table semantics from the accessibility tree. The explicit roles are
    // what keep the card form equivalent to the row form — see Table.tsx.
    render(<Table caption="Assets" columns={COLUMNS} rows={ROWS} rowKey={(row) => row.id} />);

    const table = screen.getByRole('table', { name: 'Assets' });
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
      'Source',
      'Asset',
      'Status',
    ]);
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(table.querySelectorAll('[role="rowgroup"]')).toHaveLength(2);
  });

  it('carries each column header onto its cells, which is what the card form reads', () => {
    render(<Table caption="Assets" columns={COLUMNS} rows={ROWS} rowKey={(row) => row.id} />);

    const cell = screen.getByText('app.example.com');
    expect(cell).toHaveAttribute('data-header', 'Asset');
  });

  it('renders the full technical value rather than an abbreviation', () => {
    // A domain missing its middle is a different domain. Clipping is presentational; the
    // string in the DOM is never shortened.
    const long = `${'a'.repeat(63)}.${'b'.repeat(63)}.example.com`;
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={[{ id: 'c', source: 'Manual entry', target: long, status: 'Archived' }]}
        rowKey={(row) => row.id}
      />,
    );

    expect(screen.getByText(long)).toBeInTheDocument();
  });

  it('marks the selected row with aria-selected and leaves the others unselected', () => {
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(row) => row.id}
        isSelected={(row) => row.id === 'a'}
      />,
    );

    const [, first, second] = screen.getAllByRole('row');
    expect(first).toHaveAttribute('aria-selected', 'true');
    expect(second).toHaveAttribute('aria-selected', 'false');
  });

  it('does not claim a selection model when none was given', () => {
    render(<Table caption="Assets" columns={COLUMNS} rows={ROWS} rowKey={(row) => row.id} />);

    expect(screen.getAllByRole('row')[1]).not.toHaveAttribute('aria-selected');
  });

  it('stamps the caller’s data hooks on the row, and omits the ones with no value', () => {
    // T032–T034 moved three collections off `<ul>` and onto this primitive. Each carried a
    // domain attribute on its `<li>` — `data-status` on a project, `data-current` on a
    // session, `data-outcome` on an audit entry — and the tasks required those hooks to
    // survive. Without this assertion `rowData` could be dropped in a refactor and every
    // suite would stay green, which is how this codebase has repeatedly lost a seam it
    // meant to keep.
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(row) => row.id}
        rowData={(row) => ({ status: row.status, missing: undefined })}
      />,
    );

    const [, first] = screen.getAllByRole('row');
    expect(first).toHaveAttribute('data-status', 'Ownership proven');
    // Not the string "undefined", which is what a naive spread would have written.
    expect(first).not.toHaveAttribute('data-missing');
  });

  it('does not let a data hook overwrite an attribute the row owns', () => {
    // `data-selected` belongs to the selection model. A colliding caller key must lose, or
    // a page could make a row *look* selected while the model says it is not — and the
    // stylesheet draws the selected row's heavy leading rule from that attribute.
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(row) => row.id}
        isSelected={() => false}
        rowData={() => ({ selected: 'true' })}
      />,
    );

    const [, first] = screen.getAllByRole('row');
    expect(first).not.toHaveAttribute('data-selected');
    expect(first).toHaveAttribute('aria-selected', 'false');
  });

  it('marks a row whose action is in flight as busy', () => {
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(row) => row.id}
        isBusy={(row) => row.id === 'b'}
      />,
    );

    const [, first, second] = screen.getAllByRole('row');
    expect(first).not.toHaveAttribute('aria-busy');
    expect(second).toHaveAttribute('aria-busy', 'true');
  });

  it('activates a row by Enter and by Space when it is activatable', async () => {
    const onRowActivate = vi.fn();
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(row) => row.id}
        onRowActivate={onRowActivate}
      />,
    );

    const firstRow = screen.getAllByRole('row')[1];
    expect(firstRow).toHaveAttribute('tabindex', '0');

    firstRow?.focus();
    await userEvent.keyboard('{Enter}');
    await userEvent.keyboard(' ');

    expect(onRowActivate).toHaveBeenCalledTimes(2);
    expect(onRowActivate).toHaveBeenLastCalledWith(ROWS[0]);
  });

  it('leaves rows out of the tab order when there is nothing to activate', () => {
    render(<Table caption="Assets" columns={COLUMNS} rows={ROWS} rowKey={(row) => row.id} />);

    expect(screen.getAllByRole('row')[1]).not.toHaveAttribute('tabindex');
  });

  it('reserves rows while loading and announces the wait once', () => {
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={[]}
        rowKey={(row) => row.id}
        loading
        loadingRows={4}
      />,
    );

    expect(screen.getByRole('table', { name: 'Assets' })).toHaveAttribute('aria-busy', 'true');
    // Four placeholder rows plus the header row.
    expect(screen.getAllByRole('row')).toHaveLength(5);
    expect(screen.getAllByRole('status')).toHaveLength(1);
  });

  it('hands over to the empty state rather than rendering a headed table with no rows', () => {
    render(
      <Table
        caption="Assets"
        columns={COLUMNS}
        rows={[]}
        rowKey={(row) => row.id}
        empty={<p>No assets yet.</p>}
      />,
    );

    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.getByText('No assets yet.')).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ *
 * Tabs
 * ------------------------------------------------------------------ */

function TabsHarness({ initial = 'one' }: { initial?: string }): JSX.Element {
  const [value, setValue] = useState(initial);
  return (
    <>
      <Tabs
        id="views"
        label="Project views"
        value={value}
        onChange={setValue}
        items={[
          { value: 'one', label: 'Active' },
          { value: 'two', label: 'Archived' },
          { value: 'gone', label: 'Findings', disabled: true },
          { value: 'three', label: 'All' },
        ]}
      />
      <TabPanel id="views" value={value}>
        Panel {value}
      </TabPanel>
    </>
  );
}

/* ------------------------------------------------------------------ *
 * ValueCard — the standalone half of the value card.
 *
 * The contract calls this pattern the table's collapse target *and* the standalone unit for
 * a single asset; only the first existed. The assertions that matter here are the ones about
 * the two halves staying one pattern: same columns array, same field order, same activation
 * keys as the row it collapses from.
 * ------------------------------------------------------------------ */

describe('ValueCard', () => {
  interface Asset {
    id: string;
    source: string;
    target: string;
    status: string;
  }

  const asset: Asset = {
    id: 'a1',
    source: 'Manual entry',
    target: 'app.staging.internal.example.com',
    status: 'Ownership proven',
  };

  // Deliberately the same shape `Table` takes — that is the point of the component.
  const columns: Column<Asset>[] = [
    { key: 'source', header: 'Source', render: (row) => row.source },
    { key: 'target', header: 'Asset', render: (row) => row.target, monumental: true, technical: true },
    { key: 'status', header: 'Status', render: (row) => row.status },
  ];

  it('pairs every header with its value in a description list', () => {
    render(<ValueCard id="card" columns={columns} row={asset} />);

    const card = screen.getByRole('article');
    const terms = [...card.querySelectorAll('dt')].map((node) => node.textContent);
    const values = [...card.querySelectorAll('dd')].map((node) => node.textContent);

    expect(terms).toEqual(['Source', 'Asset', 'Status']);
    expect(values).toEqual(['Manual entry', 'app.staging.internal.example.com', 'Ownership proven']);
  });

  it('renders the fields in the column order, so FR-010 priority survives', () => {
    // The same array drives the table, so this is the table's order by construction. The
    // assertion is here to catch a future version that sorts, groups or filters the columns.
    render(<ValueCard id="card" columns={columns} row={asset} />);

    const keys = [...screen.getByRole('article').querySelectorAll('[data-column]')].map((node) =>
      node.getAttribute('data-column'),
    );
    expect(keys).toEqual(columns.map((column) => column.key));
  });

  it('names the card by its monumental value', () => {
    render(<ValueCard id="card" columns={columns} row={asset} />);

    expect(
      screen.getByRole('article', { name: 'app.staging.internal.example.com' }),
    ).toBeInTheDocument();
  });

  it('is not named after a placeholder while loading', () => {
    // Pointing `aria-labelledby` at a skeleton would announce the card as its own loading bar.
    render(<ValueCard id="card" columns={columns} row={asset} loading />);

    const card = screen.getByRole('article');
    expect(card).not.toHaveAttribute('aria-labelledby');
    expect(card).toHaveAttribute('aria-busy', 'true');
  });

  it('announces loading once for the card, not once per field', () => {
    // `Skeleton` renders its label as an `sr-only` `role="status"`, so three fields carrying
    // one each would announce "Loading asset" three times for one card.
    render(<ValueCard id="card" columns={columns} row={asset} loading />);

    const announcements = screen.getAllByRole('status');
    expect(announcements).toHaveLength(1);
    expect(announcements[0]).toHaveTextContent('Loading asset');
  });

  it('is not focusable unless it is activatable', () => {
    render(<ValueCard id="card" columns={columns} row={asset} />);

    expect(screen.getByRole('article')).not.toHaveAttribute('tabindex');
  });

  it('activates on click, Enter and Space — the same keys as a table row', async () => {
    const onActivate = vi.fn();
    render(<ValueCard id="card" columns={columns} row={asset} onActivate={onActivate} />);

    const card = screen.getByRole('article');
    expect(card).toHaveAttribute('tabindex', '0');

    await userEvent.click(card);
    card.focus();
    await userEvent.keyboard('{Enter}');
    await userEvent.keyboard(' ');

    expect(onActivate).toHaveBeenCalledTimes(3);
    expect(onActivate).toHaveBeenCalledWith(asset);
  });

  it('reports selection to assistive technology, not only in the styling', () => {
    render(<ValueCard id="card" columns={columns} row={asset} selected />);

    const card = screen.getByRole('article');

    // `aria-current`, not `aria-selected`. The card is an `<article>`, and `aria-selected` is
    // not allowed on that role — it shipped that way, carried over from `Table`'s `role="row"`
    // where it *is* valid, and announced the state to nobody while reading correctly in the
    // source. Asserting the absence of the old attribute is the half that keeps a future
    // "restore parity with Table" from quietly undoing this.
    expect(card).toHaveAttribute('aria-current', 'true');
    expect(card).not.toHaveAttribute('aria-selected');
    expect(card).toHaveAttribute('data-selected', 'true');
  });

  it('omits the current marker entirely when the card is not selectable', () => {
    // `aria-current="false"` on a card nothing can select tells a screen reader there is a
    // selection model here. There is not.
    render(<ValueCard id="card" columns={columns} row={asset} />);

    const card = screen.getByRole('article');

    expect(card).not.toHaveAttribute('aria-current');
    expect(card).not.toHaveAttribute('aria-selected');
  });

  it('marks a card with an action in flight as busy', () => {
    render(<ValueCard id="card" columns={columns} row={asset} busy />);

    expect(screen.getByRole('article')).toHaveAttribute('aria-busy', 'true');
  });

  it('gives every value an id derived from the card id, so two cards can coexist', () => {
    render(
      <>
        <ValueCard id="first" columns={columns} row={asset} />
        <ValueCard id="second" columns={columns} row={{ ...asset, target: 'other.example.com' }} />
      </>,
    );

    expect(document.getElementById('first-target')).toHaveTextContent(
      'app.staging.internal.example.com',
    );
    expect(document.getElementById('second-target')).toHaveTextContent('other.example.com');
  });

  it('renders without a monumental column rather than failing over a label', () => {
    const plain: Column<Asset>[] = [{ key: 'source', header: 'Source', render: (row) => row.source }];
    render(<ValueCard id="card" columns={plain} row={asset} />);

    expect(screen.getByRole('article')).not.toHaveAttribute('aria-labelledby');
    expect(screen.getByText('Manual entry')).toBeInTheDocument();
  });
});

describe('Tabs', () => {
  it('wires each tab to its panel', () => {
    render(<TabsHarness />);

    const selected = screen.getByRole('tab', { selected: true });
    expect(selected).toHaveAccessibleName('Active');
    expect(selected).toHaveAttribute('aria-controls', 'views-panel-one');
    expect(screen.getByRole('tabpanel')).toHaveAttribute('id', 'views-panel-one');
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', 'views-tab-one');
  });

  it('keeps exactly one tab in the page tab order', () => {
    // The roving part. Without it, Tab steps through every tab in the list rather than
    // past it.
    render(<TabsHarness />);

    const reachable = screen
      .getAllByRole('tab')
      .filter((tab) => tab.getAttribute('tabindex') === '0');
    expect(reachable).toHaveLength(1);
    expect(reachable[0]).toHaveAccessibleName('Active');
  });

  it('moves selection and focus with the arrow keys, wrapping past the ends', async () => {
    render(<TabsHarness />);

    screen.getByRole('tab', { name: 'Active' }).focus();

    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Archived' })).toHaveFocus();
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Panel two');

    // Skips the disabled tab rather than trapping focus on it.
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'All' })).toHaveFocus();

    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Active' })).toHaveFocus();

    await userEvent.keyboard('{ArrowLeft}');
    expect(screen.getByRole('tab', { name: 'All' })).toHaveFocus();
  });

  it('jumps to the first and last enabled tab with Home and End', async () => {
    render(<TabsHarness initial="two" />);

    screen.getByRole('tab', { name: 'Archived' }).focus();

    await userEvent.keyboard('{End}');
    expect(screen.getByRole('tab', { name: 'All' })).toHaveFocus();

    await userEvent.keyboard('{Home}');
    expect(screen.getByRole('tab', { name: 'Active' })).toHaveFocus();
  });

  it('selects on click', async () => {
    render(<TabsHarness />);

    await userEvent.click(screen.getByRole('tab', { name: 'All' }));
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Panel three');
  });

  it('leaves a disabled tab visible and named, but unselectable', async () => {
    render(<TabsHarness />);

    const disabled = screen.getByRole('tab', { name: 'Findings' });
    expect(disabled).toBeDisabled();

    await userEvent.click(disabled);
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Panel one');
  });
});

/* ------------------------------------------------------------------ *
 * Filter
 * ------------------------------------------------------------------ */

function FilterHarness(): JSX.Element {
  const [value, setValue] = useState('');
  const [active, setActive] = useState<string[]>([]);
  return (
    <Filter
      id="assets"
      label="Filter assets"
      value={value}
      onChange={setValue}
      resultCount={2}
      totalCount={12}
      noun={['asset', 'assets']}
      facets={[
        { value: 'verified', label: 'Verified' },
        { value: 'archived', label: 'Archived', disabled: true },
      ]}
      activeFacets={active}
      onToggleFacet={(facet) => {
        setActive((current) =>
          current.includes(facet) ? current.filter((f) => f !== facet) : [...current, facet],
        );
      }}
    />
  );
}

describe('Filter', () => {
  it('labels its input and describes it with the count', () => {
    render(<FilterHarness />);

    const input = screen.getByLabelText('Filter assets');
    expect(input).toHaveAttribute('aria-describedby', 'assets-count');
    expect(document.getElementById('assets-count')).toHaveTextContent('2 of 12 assets');
  });

  it.each([
    [1, undefined, '1 asset'],
    [0, undefined, '0 assets'],
    [1, 1, '1 of 1 asset'],
    [1, 12, '1 of 12 assets'],
  ])('agrees in number: %s of %s reads "%s"', (resultCount, totalCount, sentence) => {
    render(
      <Filter
        id="n"
        label="Filter assets"
        value=""
        onChange={vi.fn()}
        resultCount={resultCount}
        {...(totalCount !== undefined ? { totalCount } : {})}
        noun={['asset', 'assets']}
      />,
    );

    expect(document.getElementById('n-count')).toHaveTextContent(new RegExp(`^${sentence}$`));
  });

  it('reports the count politely rather than interrupting', () => {
    render(<FilterHarness />);

    expect(document.getElementById('assets-count')).toHaveAttribute('aria-live', 'polite');
  });

  it('toggles a facet and reports its pressed state', async () => {
    render(<FilterHarness />);

    const facet = screen.getByRole('button', { name: 'Verified' });
    expect(facet).toHaveAttribute('aria-pressed', 'false');

    await userEvent.click(facet);
    expect(screen.getByRole('button', { name: 'Verified' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
  });

  it('keeps a disabled facet discoverable and named', () => {
    render(<FilterHarness />);

    expect(screen.getByRole('button', { name: 'Archived' })).toBeDisabled();
  });

  it('passes typing straight through', async () => {
    render(<FilterHarness />);

    await userEvent.type(screen.getByLabelText('Filter assets'), 'example.com');
    expect(screen.getByLabelText('Filter assets')).toHaveValue('example.com');
  });
});

/* ------------------------------------------------------------------ *
 * Skeleton, Readout, Wordmark
 * ------------------------------------------------------------------ */

describe('Skeleton', () => {
  it('reserves the requested number of lines and hides them from assistive technology', () => {
    const { container } = render(<Skeleton lines={3} />);

    const bars = container.querySelectorAll('[aria-hidden="true"]');
    expect(bars).toHaveLength(3);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('announces the wait once when the caller supplies a label', () => {
    render(<Skeleton lines={2} label="Loading rows" />);

    expect(screen.getByRole('status')).toHaveTextContent('Loading rows');
  });

  it('never renders fewer than one line', () => {
    const { container } = render(<Skeleton lines={0} />);

    expect(container.querySelectorAll('[aria-hidden="true"]')).toHaveLength(1);
  });
});

describe('Readout', () => {
  it('names the strip and renders each label with its full value', () => {
    const organization = 'Northwind Security Consulting Partners LLP';
    render(
      <Readout
        label="Workspace context"
        items={[
          { label: 'Organization', value: organization },
          { label: 'Project', value: 'Perimeter — Q3' },
        ]}
      />,
    );

    const strip = screen.getByRole('region', { name: 'Workspace context' });
    // The complete string is in the DOM. Clipping is presentational, so a screen reader is
    // never handed the shortened form.
    expect(within(strip).getByText(organization)).toBeInTheDocument();
    expect(within(strip).getByText('Organization')).toBeInTheDocument();
  });

  it('makes each value reachable by keyboard, since hover is never the sole affordance', () => {
    render(<Readout label="Workspace context" items={[{ label: 'Project', value: 'Q3' }]} />);

    const value = screen.getByText('Q3');
    expect(value).toHaveAttribute('tabindex', '0');
    expect(value).toHaveAttribute('title', 'Q3');
  });

  it('shows a placeholder for an absent value rather than an empty gap', () => {
    render(
      <Readout
        label="Workspace context"
        items={[{ label: 'Scope', value: '', placeholder: 'None selected' }]}
      />,
    );

    expect(screen.getByText('None selected')).toBeInTheDocument();
    expect(screen.getByText('None selected')).not.toHaveAttribute('title');
  });

  it('keeps every field present while loading, so the strip does not change height', () => {
    render(
      <Readout
        label="Workspace context"
        loading
        items={[
          { label: 'Organization', value: '' },
          { label: 'Project', value: '' },
        ]}
      />,
    );

    const strip = screen.getByRole('region', { name: 'Workspace context' });
    expect(strip).toHaveAttribute('aria-busy', 'true');
    expect(within(strip).getByText('Organization')).toBeInTheDocument();
    expect(within(strip).getByText('Project')).toBeInTheDocument();
  });
});

describe('Wordmark', () => {
  it('renders the product name as real text at both sizes', () => {
    const { container, rerender } = render(<Wordmark />);
    expect(container.textContent).toBe('AI Recon Engine');

    rerender(<Wordmark size="lg" />);
    expect(container.textContent).toBe('AI Recon Engine');
  });
});
