/**
 * Spec 004 T049 — the scan page is live, and only while it needs to be (R8, FR-028, SC-003).
 *
 * `fetch` is stubbed and timers are fake, so "within one 2 s interval" is measured in
 * advanced milliseconds rather than waited for. Three properties:
 *
 * - a state change on the server appears after one poll interval;
 * - polling stops at a terminal state — no request after it;
 * - a page with no live scan never polls at all.
 */

import { act, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';

import { ScanDetailPage } from '../src/pages/scans/ScanDetail';
import { ScanAction } from '../src/pages/targets/ScanAction';
import { SCAN_POLL_MS } from '../src/services/scans';
import type { TargetDetail } from '../src/services/targets';

const SCAN_ID = '33333333-3333-3333-3333-333333333333';
const USER = { id: '55555555-5555-5555-5555-555555555555', display_name: 'Ada' };

function scanBody(state: string, transitions: { to_state: string; from_state?: string }[]) {
  return {
    id: SCAN_ID,
    project_id: '44444444-4444-4444-4444-444444444444',
    target_id: '77777777-7777-7777-7777-777777777777',
    target_value: 'app.example-fixture.com',
    state,
    reason: null,
    eligibility_reason: null,
    basis: { form: 'ownership', grant_id: null },
    created_by: USER,
    cancelled_by: null,
    retry_of_scan_id: null,
    attempt_count: state === 'queued' ? 0 : 1,
    correlation_id: '66666666-6666-6666-6666-666666666666',
    created_at: '2026-10-18T09:00:00Z',
    started_at: null,
    finished_at: null,
    retried_by_scan_id: null,
    transitions: transitions.map((t, i) => ({
      ...t,
      reason: null,
      attempt: null,
      occurred_at: `2026-10-18T09:00:0${String(i)}Z`,
    })),
    attempts: [],
  };
}

const QUEUED = scanBody('queued', [{ to_state: 'queued' }]);
const RUNNING = scanBody('running', [
  { to_state: 'queued' },
  { from_state: 'queued', to_state: 'running' },
]);
const SUCCEEDED = scanBody('succeeded', [
  { to_state: 'queued' },
  { from_state: 'queued', to_state: 'running' },
  { from_state: 'running', to_state: 'succeeded' },
]);

function respond(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

let fetchMock: Mock<(input: unknown) => Promise<Response>>;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/**
 * The scan page now also reads `/scans/{id}/observations`, which shares the `/scans/` prefix.
 * Route by URL so the scripted detail sequence is not consumed by the observations fetch, and
 * so the request count below measures the detail poll alone.
 */
function routeScanDetail(detail: readonly unknown[]): void {
  const queue = [...detail];
  let last: unknown = detail[detail.length - 1];
  const impl = (input: unknown): Promise<Response> => {
    const u = String(input);
    if (u.includes('/observations')) return Promise.resolve(respond([]));
    last = queue.length > 0 ? queue.shift() : last;
    return Promise.resolve(respond(last));
  };
  fetchMock.mockImplementation(impl);
}

async function flush(ms = 0): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function scanRequests(): number {
  return fetchMock.mock.calls.filter(([url]) => {
    const u = String(url);
    return u.includes('/scans/') && !u.includes('/observations');
  }).length;
}

describe('scan polling', () => {
  it('shows a server-side change within one interval, and stops once terminal', async () => {
    routeScanDetail([QUEUED, RUNNING, SUCCEEDED]);
    render(
      <MemoryRouter initialEntries={[`/scans?id=${SCAN_ID}`]}>
        <ScanDetailPage />
      </MemoryRouter>,
    );
    await flush();
    expect(screen.getAllByText('Queued').length).toBeGreaterThan(0);

    await flush(SCAN_POLL_MS);
    expect(screen.getAllByText('Running').length).toBeGreaterThan(0);

    await flush(SCAN_POLL_MS);
    expect(screen.getAllByText('Succeeded').length).toBeGreaterThan(0);
    expect(scanRequests()).toBe(3);

    await flush(SCAN_POLL_MS * 5);
    expect(scanRequests()).toBe(3);
  });

  it('shows why a tool failed in a succeeded scan, not just that it did', async () => {
    const withFailure = {
      ...SUCCEEDED,
      attempts: [
        {
          number: 1,
          started_at: '2026-10-18T09:00:00Z',
          ended_at: '2026-10-18T09:00:09Z',
          outcome: 'succeeded',
          error_code: null,
          resolved_addresses: [],
          tool_outcomes: [
            { tool: 'httpx', ok: true },
            { tool: 'nuclei', ok: false, reason: 'timed_out' },
          ],
        },
      ],
    };
    routeScanDetail([withFailure]);
    render(
      <MemoryRouter initialEntries={[`/scans?id=${SCAN_ID}`]}>
        <ScanDetailPage />
      </MemoryRouter>,
    );
    await flush();
    // The failed tool carries its reason, rendered as readable text; the ran tool does not.
    expect(screen.getByText(/nuclei \(timed out\)/)).toBeInTheDocument();
    expect(screen.getByText(/httpx/)).toBeInTheDocument();
  });

  it('reads a finished scan once and never again', async () => {
    routeScanDetail([SUCCEEDED]);
    render(
      <MemoryRouter initialEntries={[`/scans?id=${SCAN_ID}`]}>
        <ScanDetailPage />
      </MemoryRouter>,
    );
    await flush(SCAN_POLL_MS * 5);
    expect(scanRequests()).toBe(1);
  });

  it('never polls for a target with no live scan', async () => {
    const target = {
      id: '77777777-7777-7777-7777-777777777777',
      scan_eligible: true,
      active_scan: null,
      last_scan: null,
      status: 'verified',
      lapsed_grant: null,
      verification: null,
    } as unknown as TargetDetail;
    render(
      <MemoryRouter>
        <ScanAction
          projectId="44444444-4444-4444-4444-444444444444"
          target={target}
          onChanged={vi.fn()}
        />
      </MemoryRouter>,
    );
    await flush(SCAN_POLL_MS * 5);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
