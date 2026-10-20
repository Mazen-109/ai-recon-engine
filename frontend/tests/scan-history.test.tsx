/**
 * Spec 004 T078 — the scan history lists (US5, FR-029, `component-states.md` §4).
 *
 * `listScans` is mocked, so each test states the page the server answered with and asserts
 * what the list asked for and what it drew. Four properties:
 *
 * - rows carry the state, who started the scan, when, and for how long; the project list
 *   adds the target, the target list does not;
 * - the state filter is read from and written to the address (US5 AS3);
 * - a list holding a live scan polls, and one holding none does not (research R8);
 * - a second page is appended, and a poll after it keeps the rows it brought.
 */

import { act, fireEvent, render, screen, within } from '@testing-library/react';
import type { JSX } from 'react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ScanHistory } from '../src/pages/scans/ScanHistory';
import * as scansApi from '../src/services/scans';
import { SCAN_POLL_MS } from '../src/services/scans';
import type { ScanHistoryScope } from '../src/services/scans';

vi.mock('../src/services/scans', async () => {
  const actual = await vi.importActual<typeof scansApi>('../src/services/scans');
  return { ...actual, listScans: vi.fn() };
});

const listScans = scansApi.listScans as unknown as ReturnType<typeof vi.fn>;

const PROJECT_ID = '11111111-1111-1111-1111-111111111111';
const TARGET_SCOPE: ScanHistoryScope = {
  kind: 'target',
  projectId: PROJECT_ID,
  targetId: '22222222-2222-2222-2222-222222222222',
};
const PROJECT_SCOPE: ScanHistoryScope = { kind: 'project', projectId: PROJECT_ID };

function scan(id: string, overrides: Record<string, unknown> = {}) {
  return {
    id: `00000000-0000-0000-0000-${id.padStart(12, '0')}`,
    project_id: PROJECT_ID,
    target_id: TARGET_SCOPE.kind === 'target' ? TARGET_SCOPE.targetId : '',
    target_value: 'app.example-fixture.com',
    state: 'succeeded',
    reason: null,
    basis: { form: 'ownership', grant_id: null },
    created_by: { id: '33333333-3333-3333-3333-333333333333', display_name: 'Ada' },
    attempt_count: 1,
    correlation_id: '44444444-4444-4444-4444-444444444444',
    created_at: `2026-10-18T09:00:${id.padStart(2, '0')}Z`,
    started_at: '2026-10-18T09:00:00Z',
    finished_at: '2026-10-18T09:03:12Z',
    ...overrides,
  };
}

function Location(): JSX.Element {
  const location = useLocation();
  return <output data-testid="location">{location.search}</output>;
}

function renderList(scope: ScanHistoryScope, url = '/projects', filterParam = 'scans') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <ScanHistory scope={scope} heading="Scan history" filterParam={filterParam} />
      <Location />
    </MemoryRouter>,
  );
}

async function settle(): Promise<void> {
  await act(async () => {
    await Promise.resolve();
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  listScans.mockResolvedValue({ items: [], next_cursor: null });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('rows (US5 AS1, AS2)', () => {
  it('shows state, who started it, when, and how long it ran', async () => {
    listScans.mockResolvedValue({
      items: [scan('2', { state: 'blocked', reason: 'denied_by_denylist' })],
      next_cursor: null,
    });
    renderList(TARGET_SCOPE);

    const table = await screen.findByRole('table');
    expect(within(table).getByText('Blocked')).toBeInTheDocument();
    expect(within(table).getByText('Ada')).toBeInTheDocument();
    expect(within(table).getByText('3m 12s')).toBeInTheDocument();
    expect(
      within(table)
        .getAllByRole('columnheader')
        .map((th) => th.textContent),
    ).toEqual(['State', 'Started by', 'Started', 'Duration']);
    expect(within(table).getByRole('link')).toHaveAttribute(
      'href',
      '/scans?id=00000000-0000-0000-0000-000000000002',
    );
  });

  it('adds the target column on the project list, and asks for the project', async () => {
    listScans.mockResolvedValue({ items: [scan('1')], next_cursor: null });
    renderList(PROJECT_SCOPE);

    const table = await screen.findByRole('table');
    expect(within(table).getByText('Target')).toBeInTheDocument();
    expect(within(table).getByText('app.example-fixture.com')).toBeInTheDocument();
    expect(listScans).toHaveBeenCalledWith(PROJECT_SCOPE, expect.anything());
  });

  it('says a scan that has not started has not, rather than leaving the cell blank', async () => {
    listScans.mockResolvedValue({
      items: [scan('1', { state: 'queued', started_at: null, finished_at: null })],
      next_cursor: null,
    });
    renderList(TARGET_SCOPE);
    expect(await screen.findByText('Not started')).toBeInTheDocument();
    expect(screen.getByText('Still going')).toBeInTheDocument();
  });

  it('says so when there are no scans', async () => {
    renderList(TARGET_SCOPE);
    expect(await screen.findByTestId('scan-history-empty')).toHaveTextContent(/no scans yet/i);
  });
});

describe('the state filter lives in the address (US5 AS3)', () => {
  it('reads the filter from the URL on load', async () => {
    renderList(TARGET_SCOPE, '/projects?scans=active');
    await settle();
    expect(listScans).toHaveBeenCalledWith(TARGET_SCOPE, {
      states: ['queued', 'running', 'cancelling'],
      cursor: undefined,
      limit: 25,
    });
    expect(screen.getByRole('radio', { name: 'active' })).toBeChecked();
  });

  it('writes a chosen filter to the URL, keeping other parameters', async () => {
    renderList(TARGET_SCOPE, '/projects?other=kept');
    await settle();
    fireEvent.click(screen.getByRole('radio', { name: 'failed' }));
    await settle();

    expect(screen.getByTestId('location').textContent).toBe('?other=kept&scans=failed');
    expect(listScans).toHaveBeenLastCalledWith(
      TARGET_SCOPE,
      expect.objectContaining({
        states: ['failed'],
      }),
    );
    expect(await screen.findByTestId('scan-history-empty')).toHaveTextContent(/match this filter/i);
  });

  it('drops the parameter for "all", and ignores a value it does not know', async () => {
    renderList(TARGET_SCOPE, '/projects?scans=paused');
    await settle();
    expect(screen.getByRole('radio', { name: 'all' })).toBeChecked();
    fireEvent.click(screen.getByRole('radio', { name: 'blocked' }));
    fireEvent.click(screen.getByRole('radio', { name: 'all' }));
    await settle();
    expect(screen.getByTestId('location').textContent).toBe('');
  });
});

describe('polling (research R8)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  });

  it('re-reads while a scan is live, and stops once none is', async () => {
    listScans
      .mockResolvedValueOnce({ items: [scan('1', { state: 'running' })], next_cursor: null })
      .mockResolvedValueOnce({ items: [scan('1')], next_cursor: null });
    renderList(TARGET_SCOPE);
    await settle();
    expect(listScans).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(SCAN_POLL_MS);
    });
    expect(listScans).toHaveBeenCalledTimes(2);
    expect(screen.getByText('Succeeded')).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(SCAN_POLL_MS * 3);
    });
    expect(listScans).toHaveBeenCalledTimes(2);
  });

  it('never polls a list with no live scan', async () => {
    listScans.mockResolvedValue({ items: [scan('1')], next_cursor: null });
    renderList(TARGET_SCOPE);
    await settle();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(SCAN_POLL_MS * 3);
    });
    expect(listScans).toHaveBeenCalledTimes(1);
  });

  it('keeps the rows a second page brought when a poll re-reads the first', async () => {
    listScans
      .mockResolvedValueOnce({
        items: [scan('9', { state: 'running' }), scan('8')],
        next_cursor: 'page-2',
      })
      .mockResolvedValueOnce({ items: [scan('7'), scan('6')], next_cursor: null })
      .mockResolvedValueOnce({ items: [scan('9'), scan('8')], next_cursor: 'page-2' });
    renderList(TARGET_SCOPE);
    await settle();

    fireEvent.click(screen.getByRole('button', { name: /load more|show more|more/i }));
    await settle();
    expect(listScans).toHaveBeenLastCalledWith(
      TARGET_SCOPE,
      expect.objectContaining({ cursor: 'page-2' }),
    );
    expect(screen.getAllByRole('row')).toHaveLength(5);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(SCAN_POLL_MS);
    });
    expect(listScans).toHaveBeenCalledTimes(3);
    expect(screen.getAllByRole('row')).toHaveLength(5);
    expect(screen.queryByText('Running')).not.toBeInTheDocument();
  });
});
