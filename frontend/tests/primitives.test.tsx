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
      noun="assets"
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
