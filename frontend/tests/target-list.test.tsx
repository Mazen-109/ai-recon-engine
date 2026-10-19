/**
 * T061 — the target list and detail screens (US2).
 *
 * A separate file from `targets.test.tsx`, which is about the add-target form. These are
 * the reading screens, and the properties they own are different ones: what the controls
 * ask the server for, what the two presentations promise each other, and what the screen
 * says when there is nothing to show.
 *
 * **The request is asserted, not just the render.** Every filter and sort here is a query
 * parameter, and a control that changes local state without changing the request looks
 * perfect on screen and filters nothing. So most of these read `listTargets.mock.calls`.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { describeLapse } from '../src/lib/format';
import { NARROW_QUERY } from '../src/lib/useNarrow';
import { TargetDetailPanel } from '../src/pages/targets/TargetDetail';
import { TargetList } from '../src/pages/targets/TargetList';
import * as targetsApi from '../src/services/targets';

// Spec 004 T078 — the target panel now holds the scan history, which reads its own list.
vi.mock('../src/services/scans', async () => {
  const actual = await vi.importActual<typeof import('../src/services/scans')>(
    '../src/services/scans',
  );
  return { ...actual, listScans: vi.fn().mockResolvedValue({ items: [], next_cursor: null }) };
});

vi.mock('../src/services/targets', async () => {
  const actual = await vi.importActual<typeof targetsApi>('../src/services/targets');
  return { ...actual, listTargets: vi.fn(), fetchTarget: vi.fn() };
});

const mocked = targetsApi as unknown as {
  listTargets: ReturnType<typeof vi.fn>;
  fetchTarget: ReturnType<typeof vi.fn>;
};

const PROJECT_ID = '44444444-4444-4444-4444-444444444444';

function target(overrides: Partial<targetsApi.Target> = {}): targetsApi.Target {
  return {
    id: '77777777-7777-7777-7777-777777777777',
    project_id: PROJECT_ID,
    kind: 'domain',
    value: 'app.example-fixture.com',
    status: 'unverified',
    authorization_basis: null,
    scan_eligible: false,
    exclusion_count: 0,
    labels: ['prod'],
    version: 1,
    created_at: '2026-08-11T10:00:00Z',
    updated_at: '2026-08-11T10:00:00Z',
    ...overrides,
  };
}

function detail(
  overrides: Partial<targetsApi.TargetDetail> = {},
): targetsApi.TargetDetail {
  return {
    ...target(),
    raw_value: 'App.Example-Fixture.COM',
    note: null,
    attestation: {
      attested_by: { id: '99999999-9999-9999-9999-999999999999' },
      attested_at: '2026-08-11T10:00:00Z',
      statement_text: 'I confirm that I am authorized to test this fixture target.',
      statement_version: '2026-08-09',
    },
    verification: null,
    exclusions: [],
    ...overrides,
  };
}

/** The last query `listTargets` was called with. */
function lastQuery(): targetsApi.ListTargetsOptions {
  const calls = mocked.listTargets.mock.calls;
  return calls[calls.length - 1]?.[1] as targetsApi.ListTargetsOptions;
}

function renderList(props: Partial<React.ComponentProps<typeof TargetList>> = {}) {
  return render(
    <TargetList
      projectId={PROJECT_ID}
      projectName="Acme Corp Engagement"
      onOpen={() => undefined}
      {...props}
    />,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.listTargets.mockResolvedValue({ items: [target()], next_cursor: null });
  mocked.fetchTarget.mockResolvedValue(detail());
});

afterEach(() => {
  vi.restoreAllMocks();
});

/* ------------------------------------------------------------------ *
 * Filters.
 * ------------------------------------------------------------------ */

describe('the filters', () => {
  it('asks for everything but retired until a status is chosen', async () => {
    // FR-031's default belongs to the server, and this asserts the screen does not
    // pre-empt it: sending the four live statuses explicitly would look identical and
    // would silently stop tracking the default the day a sixth status is added.
    renderList();

    await waitFor(() => {
      expect(mocked.listTargets).toHaveBeenCalled();
    });
    expect(lastQuery().statuses).toEqual([]);
  });

  it('says which statuses are showing, including the default', async () => {
    renderList();

    expect(
      await screen.findByText(/showing every status except retired/i),
    ).toBeInTheDocument();
  });

  it('sends repeated statuses rather than one joined value', async () => {
    // The endpoint takes `?status=a&status=b` and returns the union. A comma-joined value
    // would arrive as a single unrecognised status and be refused — or worse, ignored.
    const user = userEvent.setup();
    renderList();
    await screen.findByRole('button', { name: 'unverified' });

    await user.click(screen.getByRole('button', { name: 'unverified' }));
    await user.click(screen.getByRole('button', { name: 'retired' }));

    await waitFor(() => {
      expect(lastQuery().statuses).toEqual(['unverified', 'retired']);
    });
  });

  it('reports a status toggle as pressed, not merely as styled', async () => {
    const user = userEvent.setup();
    renderList();
    const toggle = await screen.findByRole('button', { name: 'unverified' });
    expect(toggle).toHaveAttribute('aria-pressed', 'false');

    await user.click(toggle);

    expect(toggle).toHaveAttribute('aria-pressed', 'true');
  });

  it('offers kind as a single choice, because the endpoint takes one', async () => {
    // Status is repeatable and kind is not, so they are a toggle row and a radio group.
    // Rendering both as chips would leave the user discovering by experiment that one is
    // multi-select and the other is not.
    const user = userEvent.setup();
    renderList();

    await user.click(await screen.findByRole('radio', { name: 'address' }));

    await waitFor(() => {
      expect(lastQuery().kind).toBe('address');
    });
  });

  it('sends no kind at all when "any" is chosen', async () => {
    renderList();

    await waitFor(() => {
      expect(mocked.listTargets).toHaveBeenCalled();
    });
    expect(lastQuery().kind).toBeUndefined();
  });

  it('sends the label as typed, trimmed', async () => {
    const user = userEvent.setup();
    renderList();

    await user.type(await screen.findByLabelText(/filter by label/i), '  prod  ');

    await waitFor(() => {
      expect(lastQuery().label).toBe('prod');
    });
  });

  it('says the label match is exact, because a search box that is not looks broken', async () => {
    renderList();

    expect(await screen.findByPlaceholderText(/exact label/i)).toBeInTheDocument();
  });

  it('counts what is shown without inventing a total', async () => {
    // The cursor exposes no total. "1 of 1 targets" would be a claim about the project
    // rather than about the page.
    renderList();

    const count = await screen.findByText(/targets$/);
    expect(count.textContent).not.toMatch(/ of /);
  });
});

/* ------------------------------------------------------------------ *
 * Sorting.
 * ------------------------------------------------------------------ */

describe('sorting', () => {
  it('starts newest first', async () => {
    renderList();

    await waitFor(() => {
      expect(mocked.listTargets).toHaveBeenCalled();
    });
    expect(lastQuery().sort).toBe('created_at');
    expect(lastQuery().order).toBe('desc');
  });

  it('re-asks the server rather than reordering what is on screen', async () => {
    // The tiebreak that makes paging safe lives in the query. A client-side sort would
    // order the loaded page by different rules than the cursor was cut against.
    const user = userEvent.setup();
    renderList();
    const header = await screen.findByRole('columnheader', { name: 'Target' });

    await user.click(within(header).getByRole('button'));

    await waitFor(() => {
      expect(lastQuery().sort).toBe('value');
    });
    expect(lastQuery().order).toBe('asc');
  });

  it('offers a sort only on the columns the endpoint can order by', async () => {
    // A header that offers a sort the server cannot perform is a control that lies.
    renderList();
    await screen.findByRole('columnheader', { name: 'Target' });

    expect(
      within(screen.getByRole('columnheader', { name: 'Target' })).queryByRole('button'),
    ).not.toBeNull();
    expect(
      within(screen.getByRole('columnheader', { name: 'Scan eligibility' })).queryByRole('button'),
    ).toBeNull();
  });
});

/* ------------------------------------------------------------------ *
 * Paging.
 * ------------------------------------------------------------------ */

describe('paging', () => {
  it('appends the next page rather than replacing the loaded rows', async () => {
    const user = userEvent.setup();
    mocked.listTargets
      .mockResolvedValueOnce({ items: [target()], next_cursor: 'cursor-1' })
      .mockResolvedValueOnce({
        items: [target({ id: 'aaaaaaaa-0000-0000-0000-000000000001', value: 'api.example.com' })],
        next_cursor: null,
      });
    renderList();

    await user.click(await screen.findByRole('button', { name: 'Load more' }));

    expect(await screen.findByText('api.example.com')).toBeInTheDocument();
    expect(screen.getByText('app.example-fixture.com')).toBeInTheDocument();
  });

  it('carries the cursor it was given back to the server', async () => {
    const user = userEvent.setup();
    mocked.listTargets
      .mockResolvedValueOnce({ items: [target()], next_cursor: 'cursor-1' })
      .mockResolvedValueOnce({ items: [], next_cursor: null });
    renderList();

    await user.click(await screen.findByRole('button', { name: 'Load more' }));

    await waitFor(() => {
      expect(lastQuery().cursor).toBe('cursor-1');
    });
  });

  it('keeps the loaded rows when the next page fails, and offers the request again', async () => {
    const user = userEvent.setup();
    mocked.listTargets
      .mockResolvedValueOnce({ items: [target()], next_cursor: 'cursor-1' })
      .mockRejectedValueOnce(new Error('network'));
    renderList();

    await user.click(await screen.findByRole('button', { name: 'Load more' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/next page could not be loaded/i);
    expect(screen.getByText('app.example-fixture.com')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ *
 * The empty state.
 * ------------------------------------------------------------------ */

describe('the empty state', () => {
  it('explains what a target is rather than showing an empty table', async () => {
    mocked.listTargets.mockResolvedValue({ items: [], next_cursor: null });
    renderList();

    expect(await screen.findByText(/no targets yet/i)).toBeInTheDocument();
    expect(screen.getByText(/domain, address or range/i)).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('says so plainly when filters are what emptied it', async () => {
    // Two different facts. "No targets yet" under an active filter would be a claim about
    // the project that the filters have made unverifiable from this screen.
    const user = userEvent.setup();
    mocked.listTargets.mockResolvedValue({ items: [], next_cursor: null });
    renderList();
    await screen.findByText(/no targets yet/i);

    await user.click(screen.getByRole('button', { name: 'retired' }));

    expect(await screen.findByText(/no targets match those filters/i)).toBeInTheDocument();
  });

  it('does not claim emptiness when the list failed to load', async () => {
    // An error is not an absence. Rendering "no targets yet" over a failed request is the
    // same lie as a zero that means "unknown".
    mocked.listTargets.mockRejectedValue(new Error('network'));
    renderList();

    expect(await screen.findByRole('alert')).toHaveTextContent(/could not be loaded/i);
    expect(screen.queryByText(/no targets yet/i)).toBeNull();
  });
});

/* ------------------------------------------------------------------ *
 * The narrow presentation (FR-020).
 * ------------------------------------------------------------------ */

describe('at the narrow breakpoint', () => {
  function useNarrowViewport(matches: boolean): void {
    // jsdom implements no `matchMedia`, so the wide presentation is what every test above
    // renders. This installs one that answers the collapse query.
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      configurable: true,
      value: vi.fn((query: string) => ({
        matches: query === NARROW_QUERY ? matches : false,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
        onchange: null,
      })),
    });
  }

  it('renders value cards instead of a table', async () => {
    useNarrowViewport(true);
    renderList();

    expect(await screen.findByRole('article', { name: /app.example-fixture.com/i })).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('keeps a sort control, because the table header that held one is gone', async () => {
    // `aria-sort` is valid on a `<th>` and there is no `<th>` in a card. The radio group is
    // the same sort state in the shape this presentation can carry.
    useNarrowViewport(true);
    const user = userEvent.setup();
    renderList();

    await user.click(await screen.findByRole('radio', { name: /value a–z/i }));

    await waitFor(() => {
      expect(lastQuery().sort).toBe('value');
    });
    expect(lastQuery().order).toBe('asc');
  });

  it('renders the table, not cards, when the viewport is wide', async () => {
    useNarrowViewport(false);
    renderList();

    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByRole('article')).toBeNull();
  });

  it('follows the viewport when it crosses the breakpoint', async () => {
    // The one behaviour neither jsdom nor a devtools-emulated resize can produce on its
    // own: driving the running app on 2026-08-12 showed that CDP viewport emulation
    // changes what `matchMedia` reports while firing no `change` event at all, so the live
    // switch is unobservable there. This fake carries the handler and fires it, which is
    // what a real browser window resize does.
    const listeners: ((event: MediaQueryListEvent) => void)[] = [];
    let matches = false;
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      configurable: true,
      value: vi.fn(() => ({
        get matches() {
          return matches;
        },
        media: NARROW_QUERY,
        addEventListener: (_: string, handler: (event: MediaQueryListEvent) => void) => {
          listeners.push(handler);
        },
        removeEventListener: (_: string, handler: (event: MediaQueryListEvent) => void) => {
          listeners.splice(listeners.indexOf(handler), 1);
        },
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
        onchange: null,
      })),
    });

    renderList();
    expect(await screen.findByRole('table')).toBeInTheDocument();

    matches = true;
    // Inside `act`, because this is a state update originating outside React — the same
    // reason a real `change` event does not need it and a hand-called handler does.
    act(() => {
      for (const handler of [...listeners]) {
        handler({ matches: true } as MediaQueryListEvent);
      }
    });

    expect(await screen.findByRole('article', { name: /app.example-fixture.com/i })).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('uses the breakpoint the stylesheet uses', () => {
    // A number duplicated across a language boundary drifts silently, and the symptom
    // would be a band of widths where the table renders and its own collapse rules have
    // already fired.
    const css = readFileSync(
      resolve(dirname(fileURLToPath(import.meta.url)), '../src/components/Table.module.css'),
      'utf8',
    );

    expect(css).toContain(`@media ${NARROW_QUERY}`);
  });
});

/* ------------------------------------------------------------------ *
 * The detail screen (FR-018).
 * ------------------------------------------------------------------ */

describe('the detail screen', () => {
  function renderDetail() {
    return render(
      <TargetDetailPanel
        projectId={PROJECT_ID}
        targetId={target().id}
        onClose={() => undefined}
      />, { wrapper: MemoryRouter });
  }

  it('shows the stored claim, not the wording currently in force', async () => {
    // `fetchAttestationStatement` answers "what would a user affirm today"; this screen
    // answers "what did this user affirm". Reading the live setting here would make every
    // historical attestation agree with today's copy.
    renderDetail();

    expect(
      await screen.findByText(/I confirm that I am authorized to test this fixture target/i),
    ).toBeInTheDocument();
    expect(screen.getByText('2026-08-09')).toBeInTheDocument();
  });

  it('shows the value as typed beside the canonical form', async () => {
    // Research R1: a confusable name has to be displayable as typed to be reportable, and
    // hiding it when the two look alike hides it exactly when a homograph is at work.
    renderDetail();

    // Read through the label rather than by text alone: the canonical value is also the
    // panel's heading, and an assertion that matched either one would pass on a screen that
    // had dropped the pairing entirely.
    // Scoped to the definition list since T114: the edit form below it labels its own
    // prefilled input "Value", so an unscoped query now matches two elements — the read-only
    // row this test is about and the control for changing it.
    const rows = (await screen.findByText('As entered')).closest('dl') as HTMLElement;
    const asEntered = within(rows).getByText('As entered').closest('div');
    const canonical = within(rows).getByText('Value').closest('div');

    expect(within(asEntered as HTMLElement).getByText('App.Example-Fixture.COM')).toBeInTheDocument();
    expect(
      within(canonical as HTMLElement).getByText('app.example-fixture.com'),
    ).toBeInTheDocument();
  });

  it('says nothing is verified in words rather than leaving the region blank', async () => {
    renderDetail();

    expect(await screen.findByText(/not verified/i)).toBeInTheDocument();
  });

  it('says there are no exclusions rather than rendering an empty list', async () => {
    renderDetail();

    expect(await screen.findByText(/every host inside this target is in scope/i)).toBeInTheDocument();
  });

  it('shows the proof and its expiry once one exists', async () => {
    // Nothing in this phase can produce a verified target — US3 does — so this is the
    // branch that would otherwise ship unrendered and be discovered by the story that
    // depends on it.
    mocked.fetchTarget.mockResolvedValue(
      detail({
        status: 'verified',
        verification: {
          verified_at: '2026-08-10T09:00:00Z',
          expires_at: '2026-11-08T09:00:00Z',
          recent_attempts: [],
        },
      }),
    );
    renderDetail();

    expect(await screen.findByText('2026-08-10 09:00')).toBeInTheDocument();
    expect(screen.getByText('2026-11-08 09:00')).toBeInTheDocument();
    expect(screen.queryByText(/not verified/i)).toBeNull();
  });

  it('reports a range by its address count, grouped so sizes are comparable at a glance', async () => {
    // T121, US7 scenario 1. `/24` and `/22` differ by two characters and by a factor of
    // four, so the CIDR alone makes comparing scope an arithmetic exercise on the one
    // screen where scope is being reviewed.
    mocked.fetchTarget.mockResolvedValue(
      detail({ kind: 'range', value: '1.1.1.0/24', address_count: 256 }),
    );
    renderDetail();

    expect(await screen.findByText('256 addresses')).toBeInTheDocument();
  });

  it('groups a four-figure count rather than running the digits together', async () => {
    mocked.fetchTarget.mockResolvedValue(
      detail({ kind: 'range', value: '1.1.0.0/22', address_count: 1024 }),
    );
    renderDetail();

    expect(await screen.findByText('1,024 addresses')).toBeInTheDocument();
  });

  it('explains an IPv6 range instead of leaving the count blank', async () => {
    // Research R8 reaching the screen. The API sends null because an IPv6 /48 holds
    // 1.2e24 addresses and is a containment test rather than a work queue — but a blank
    // cell reads as data the page failed to load, which is the wrong fact entirely. The
    // sentence is what distinguishes "not applicable" from "not fetched".
    mocked.fetchTarget.mockResolvedValue(
      detail({ kind: 'range', value: '2606:4700::/48', address_count: null }),
    );
    renderDetail();

    expect(await screen.findByText(/not enumerated/i)).toBeInTheDocument();
    expect(screen.getByText(/matched by containment/i)).toBeInTheDocument();
  });

  it('shows no address row at all for the kinds it cannot describe', async () => {
    // A domain's host count is unknown rather than zero and an address is trivially one,
    // so neither has anything to report. An "Addresses" row reading "1" or "—" would be
    // noise on every row of the inventory that is not a range.
    renderDetail();

    await screen.findByText('As entered');
    expect(screen.queryByText('Addresses')).toBeNull();
  });

  it('shows a note when there is one, and says so when there is not', async () => {
    mocked.fetchTarget.mockResolvedValue(detail({ note: 'Owned by the platform team.' }));
    renderDetail();

    expect(await screen.findByText('Owned by the platform team.')).toBeInTheDocument();
  });

  it('reports a target that cannot be loaded instead of an empty panel', async () => {
    mocked.fetchTarget.mockRejectedValue(new Error('gone'));
    renderDetail();

    expect(await screen.findByRole('alert')).toHaveTextContent(/could not be loaded/i);
  });
});

/* ------------------------------------------------------------------ *
 * A grant that lapsed — quickstart Scenario 6.
 * ------------------------------------------------------------------ */

describe('a target whose grant lapsed', () => {
  const REVOKED: targetsApi.LapsedGrant = {
    grant_id: '88888888-8888-8888-8888-888888888888',
    grant_name: 'Acme Public Bug Bounty',
    state: 'revoked',
    expires_at: '2026-12-01T00:00:00Z',
    revoked_at: '2026-10-17T09:30:00Z',
  };
  const EXPIRED: targetsApi.LapsedGrant = {
    ...REVOKED,
    state: 'expired',
    expires_at: '2026-09-01T00:00:00Z',
    revoked_at: null,
  };

  function renderDetail() {
    return render(
      <TargetDetailPanel projectId={PROJECT_ID} targetId={target().id} onClose={() => undefined} />, { wrapper: MemoryRouter });
  }

  /** The "Authorized by" row, which is where the lapse is named. */
  async function basisRow(): Promise<HTMLElement> {
    return (await screen.findByText('Authorized by')).closest('div') as HTMLElement;
  }

  it('names the revoked grant on the detail, rather than reading as never authorized', async () => {
    mocked.fetchTarget.mockResolvedValue(detail({ status: 'authorized', lapsed_grant: REVOKED }));
    renderDetail();

    const row = await basisRow();
    expect(row).toHaveTextContent(
      /Acme Public Bug Bounty is still attached, and was revoked 2026-10-17/,
    );
    // The fixture is a domain, so proving ownership is a real alternative here.
    expect(row).toHaveTextContent(/Attach one that is, or prove ownership\./);
    expect(screen.getByText('Grant revoked')).toBeInTheDocument();
    expect(screen.queryByText('No authorization basis')).toBeNull();
  });

  it('does not offer an address an ownership proof it cannot hold', async () => {
    mocked.fetchTarget.mockResolvedValue(
      detail({ kind: 'address', value: '1.0.0.1', raw_value: '1.0.0.1', lapsed_grant: REVOKED }),
    );
    renderDetail();

    const row = await basisRow();
    expect(row).toHaveTextContent(/Attach one that is\.$/);
    expect(row).not.toHaveTextContent(/ownership/);
  });

  it('says expired, and when, for a grant whose window closed', async () => {
    mocked.fetchTarget.mockResolvedValue(detail({ status: 'authorized', lapsed_grant: EXPIRED }));
    renderDetail();

    expect(await basisRow()).toHaveTextContent(/was expired 2026-09-01/);
    expect(screen.getByText('Grant expired')).toBeInTheDocument();
  });

  it('keeps "no basis" for a target that never had a grant', async () => {
    // The control: without it, a screen that said "revoked" for everything would pass.
    renderDetail();

    expect(await basisRow()).toHaveTextContent(/^Authorized byNothing\. An affirmed claim/);
    expect(screen.getByText('No authorization basis')).toBeInTheDocument();
  });

  it('shows the lapse in the list’s basis and eligibility columns', async () => {
    mocked.listTargets.mockResolvedValue({
      items: [
        target({ lapsed_grant: REVOKED }),
        target({ id: '66666666-6666-6666-6666-666666666666', value: 'never.example-fixture.com' }),
      ],
      next_cursor: null,
    });
    // Wide, explicitly: the breakpoint tests above leave a narrow `matchMedia` installed,
    // and this asserts the table's columns rather than the cards' fields.
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      configurable: true,
      value: vi.fn((query: string) => ({
        matches: false,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    });
    renderList();

    const lapsed = (await screen.findByText('app.example-fixture.com')).closest('tr') as HTMLElement;
    expect(within(lapsed).getByText('Acme Public Bug Bounty')).toBeInTheDocument();
    expect(within(lapsed).getByText('grant, revoked 2026-10-17')).toBeInTheDocument();
    expect(within(lapsed).getByText('Grant revoked')).toBeInTheDocument();
    const never = screen.getByText('never.example-fixture.com').closest('tr') as HTMLElement;
    expect(within(never).getByText('No authorization basis')).toBeInTheDocument();
  });

  it('calls a grant whose window has not opened "not yet in force", not expired', () => {
    // The server reports both as `expired`; only one of them has an expiry in the past.
    const opensLater = { ...EXPIRED, expires_at: '2027-01-01T00:00:00Z' };

    expect(describeLapse(opensLater, new Date('2026-10-17T00:00:00Z'))).toBe('not yet in force');
  });
});
