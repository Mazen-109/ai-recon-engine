/**
 * Spec 004 T071 — Retry on a Failed or Blocked scan, landing on the new scan.
 */

import { render, screen } from '@testing-library/react';
import type { JSX } from 'react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useSearchParams } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { RetryScan } from '../src/pages/scans/RetryScan';
import { ApiError } from '../src/services/api';
import * as scansApi from '../src/services/scans';

vi.mock('../src/services/scans', async () => {
  const actual = await vi.importActual<typeof scansApi>('../src/services/scans');
  return { ...actual, retryScan: vi.fn() };
});

const mocked = scansApi as unknown as { retryScan: ReturnType<typeof vi.fn> };
const OLD = '33333333-3333-3333-3333-333333333333';
const NEW = '88888888-8888-8888-8888-888888888888';

function Landed(): JSX.Element {
  const [params] = useSearchParams();
  return <p>Now showing {params.get('id')}</p>;
}

function show(state: Parameters<typeof RetryScan>[0]['state']) {
  return render(
    <MemoryRouter initialEntries={[`/scans?id=${OLD}`]}>
      <Routes>
        <Route
          path="/scans"
          element={
            <>
              <RetryScan scanId={OLD} state={state} />
              <Landed />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  mocked.retryScan.mockReset();
});

describe('RetryScan', () => {
  it.each(['failed', 'blocked'] as const)(
    'retries a %s scan and opens the new one',
    async (state) => {
      mocked.retryScan.mockResolvedValue({ id: NEW });
      show(state);
      await userEvent.click(screen.getByRole('button', { name: 'Retry scan' }));
      expect(mocked.retryScan).toHaveBeenCalledWith(OLD);
      expect(await screen.findByText(`Now showing ${NEW}`)).toBeInTheDocument();
    },
  );

  it.each(['queued', 'running', 'cancelling', 'succeeded', 'cancelled'] as const)(
    'offers nothing for a %s scan',
    (state) => {
      show(state);
      expect(screen.queryByRole('button', { name: 'Retry scan' })).toBeNull();
    },
  );

  it('says why a retry was refused, in the eligibility sentence', async () => {
    mocked.retryScan.mockRejectedValue(
      new ApiError(422, {
        type: 'about:blank',
        title: 'Unprocessable',
        status: 422,
        rule: 'scan_target_ineligible',
        eligibility_reason: 'target_retired',
      } as never),
    );
    show('failed');
    await userEvent.click(screen.getByRole('button', { name: 'Retry scan' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/target is retired/);
    expect(screen.getByText(`Now showing ${OLD}`)).toBeInTheDocument();
  });
});
