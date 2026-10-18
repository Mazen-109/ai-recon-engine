/**
 * Spec 004 T049, T058 — the scan action on a target (`contracts/component-states.md` §3).
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ScanAction } from '../src/pages/targets/ScanAction';
import { ApiError } from '../src/services/api';
import * as scansApi from '../src/services/scans';
import type { TargetDetail } from '../src/services/targets';

vi.mock('../src/services/scans', async () => {
  const actual = await vi.importActual<typeof scansApi>('../src/services/scans');
  return { ...actual, startScan: vi.fn() };
});

const mocked = scansApi as unknown as { startScan: ReturnType<typeof vi.fn> };

const PROJECT_ID = '44444444-4444-4444-4444-444444444444';
const SCAN_ID = '33333333-3333-3333-3333-333333333333';

function target(overrides: Partial<TargetDetail> = {}): TargetDetail {
  return {
    id: '77777777-7777-7777-7777-777777777777',
    scan_eligible: true,
    status: 'verified',
    lapsed_grant: null,
    verification: null,
    active_scan: null,
    last_scan: null,
    ...overrides,
  } as unknown as TargetDetail;
}

const RUNNING_SCAN = {
  id: SCAN_ID,
  project_id: PROJECT_ID,
  target_id: '77777777-7777-7777-7777-777777777777',
  target_value: 'app.example-fixture.com',
  state: 'running',
  reason: null,
  eligibility_reason: null,
  basis: { form: 'ownership', grant_id: null },
  created_by: { id: '55555555-5555-5555-5555-555555555555', display_name: 'Ada' },
  attempt_count: 1,
  correlation_id: '66666666-6666-6666-6666-666666666666',
  created_at: '2026-10-18T09:00:00Z',
  transitions: [{ to_state: 'queued', occurred_at: '2026-10-18T09:00:00Z' }],
  attempts: [],
};

function show(props: { target: TargetDetail; onChanged?: () => void }) {
  const onChanged = props.onChanged ?? vi.fn();
  render(
    <MemoryRouter>
      <ScanAction projectId={PROJECT_ID} target={props.target} onChanged={onChanged} />
    </MemoryRouter>,
  );
  return onChanged;
}

function refusal(status: number, body: Record<string, unknown>): ApiError {
  return new ApiError(status, { type: 'about:blank', title: 'Refused', status, ...body });
}

beforeEach(() => {
  mocked.startScan.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ScanAction', () => {
  it('starts a scan of an eligible target and re-reads the target', async () => {
    mocked.startScan.mockResolvedValue({ id: SCAN_ID });
    const onChanged = show({ target: target() });
    await userEvent.click(screen.getByRole('button', { name: 'Start scan' }));
    expect(mocked.startScan).toHaveBeenCalledWith(
      PROJECT_ID,
      '77777777-7777-7777-7777-777777777777',
    );
    await waitFor(() => {
      expect(onChanged).toHaveBeenCalled();
    });
  });

  it('ignores a second press while the first is in flight', async () => {
    let finish: (value: unknown) => void = () => undefined;
    mocked.startScan.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    show({ target: target() });
    const button = screen.getByRole('button', { name: 'Start scan' });
    await userEvent.click(button);
    await userEvent.click(button);
    finish({ id: SCAN_ID });
    expect(mocked.startScan).toHaveBeenCalledTimes(1);
  });

  it('disables Start for an ineligible target and says why, linked by aria-describedby', () => {
    show({ target: target({ scan_eligible: false, status: 'unverified' }) });
    const button = screen.getByRole('button', { name: 'Start scan' });
    expect(button).toBeDisabled();
    const describedBy = button.getAttribute('aria-describedby');
    expect(describedBy).not.toBeNull();
    expect(document.getElementById(describedBy ?? '')).toHaveTextContent(
      /Nothing authorizes scanning this target/,
    );
    expect(button).toHaveAccessibleDescription(/Nothing authorizes scanning this target/);
  });

  it('names a revoked grant rather than a missing basis', () => {
    show({
      target: target({
        scan_eligible: false,
        lapsed_grant: { state: 'revoked' } as TargetDetail['lapsed_grant'],
      }),
    });
    expect(screen.getByRole('button', { name: 'Start scan' })).toHaveAccessibleDescription(
      /grant was revoked/,
    );
  });

  it('shows a 422 inline as its eligibility sentence, and re-reads the target', async () => {
    mocked.startScan.mockRejectedValue(
      refusal(422, { rule: 'scan_target_ineligible', eligibility_reason: 'grant_expired' }),
    );
    const onChanged = show({ target: target() });
    await userEvent.click(screen.getByRole('button', { name: 'Start scan' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/grant has expired/);
    expect(onChanged).toHaveBeenCalled();
  });

  it('shows a 409 inline and re-reads the target', async () => {
    mocked.startScan.mockRejectedValue(
      refusal(409, { rule: 'scan_already_active', active_scan_id: SCAN_ID }),
    );
    const onChanged = show({ target: target() });
    await userEvent.click(screen.getByRole('button', { name: 'Start scan' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/already has a scan in progress/);
    expect(onChanged).toHaveBeenCalled();
  });

  it('replaces Start with the live label and a link while a scan is active', async () => {
    // `useScan` reads through `fetch` itself, so the network is stubbed, not the module.
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(RUNNING_SCAN), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );
    show({ target: target({ active_scan: { id: SCAN_ID, state: 'queued' } }) });
    expect(screen.queryByRole('button', { name: 'Start scan' })).toBeNull();
    expect(screen.getByRole('link', { name: 'Open this scan' })).toHaveAttribute(
      'href',
      `/scans?id=${SCAN_ID}`,
    );
    expect(await screen.findByText('Running')).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it('links the last finished scan', () => {
    show({
      target: target({
        last_scan: {
          id: SCAN_ID,
          state: 'blocked',
          reason: 'denied_by_denylist',
          finished_at: null,
        },
      }),
    });
    expect(screen.getByRole('link', { name: 'Blocked' })).toHaveAttribute(
      'href',
      `/scans?id=${SCAN_ID}`,
    );
  });
});
