/**
 * Spec 004 T064 — Cancel, with confirmation only when Running (component-states §3).
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { CancelScan } from '../src/pages/scans/CancelScan';
import { ApiError } from '../src/services/api';
import * as scansApi from '../src/services/scans';

vi.mock('../src/services/scans', async () => {
  const actual = await vi.importActual<typeof scansApi>('../src/services/scans');
  return { ...actual, cancelScan: vi.fn() };
});

const mocked = scansApi as unknown as { cancelScan: ReturnType<typeof vi.fn> };
const SCAN_ID = '33333333-3333-3333-3333-333333333333';

beforeEach(() => {
  mocked.cancelScan.mockReset();
  mocked.cancelScan.mockResolvedValue({ id: SCAN_ID });
});

describe('CancelScan', () => {
  it('cancels a queued scan at once, without a confirmation', async () => {
    const onChanged = vi.fn();
    render(<CancelScan scanId={SCAN_ID} state="queued" onChanged={onChanged} />);
    await userEvent.click(screen.getByRole('button', { name: 'Cancel scan' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(mocked.cancelScan).toHaveBeenCalledWith(SCAN_ID);
    await waitFor(() => {
      expect(onChanged).toHaveBeenCalled();
    });
  });

  it('asks first when running, with the safe choice focused', async () => {
    render(<CancelScan scanId={SCAN_ID} state="running" onChanged={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: 'Cancel scan' }));
    const dialog = screen.getByRole('dialog', { name: 'Cancel this running scan?' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByRole('button', { name: 'Keep running' })).toHaveFocus();
    expect(mocked.cancelScan).not.toHaveBeenCalled();
  });

  it('treats Escape as keep running, never as cancel', async () => {
    render(<CancelScan scanId={SCAN_ID} state="running" onChanged={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: 'Cancel scan' }));
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(mocked.cancelScan).not.toHaveBeenCalled();
  });

  it('cancels a running scan once confirmed', async () => {
    const onChanged = vi.fn();
    render(<CancelScan scanId={SCAN_ID} state="running" onChanged={onChanged} />);
    await userEvent.click(screen.getByRole('button', { name: 'Cancel scan' }));
    const buttons = screen.getAllByRole('button', { name: 'Cancel scan' });
    await userEvent.click(buttons.at(-1) as HTMLElement);
    expect(mocked.cancelScan).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(onChanged).toHaveBeenCalled();
    });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('names the state a scan reached when the cancellation lost the race', async () => {
    mocked.cancelScan.mockRejectedValue(
      new ApiError(409, {
        type: 'about:blank',
        title: 'Conflict',
        status: 409,
        rule: 'scan_terminal',
        state: 'succeeded',
      } as never),
    );
    render(<CancelScan scanId={SCAN_ID} state="queued" onChanged={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: 'Cancel scan' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/already ended \(succeeded\)/);
  });

  it.each(['cancelling', 'succeeded', 'failed', 'blocked', 'cancelled'] as const)(
    'offers nothing for a %s scan',
    (state) => {
      const { container } = render(
        <CancelScan scanId={SCAN_ID} state={state} onChanged={vi.fn()} />,
      );
      expect(container).toBeEmptyDOMElement();
    },
  );
});
