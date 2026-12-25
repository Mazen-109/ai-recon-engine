/**
 * Spec 006 T032 — the per-scan Burp proxy bridge control (US3).
 *
 * The endpoint is validated server-side; a `422 bridge_endpoint_invalid` is surfaced in
 * place rather than discovered as a tool failure mid-scan. These assert the happy path, the
 * explicit-off path, and that the domain refusal reaches the user as a sentence.
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { BridgeToggle } from '../src/pages/scans/BridgeToggle';
import { ApiError } from '../src/services/api';
import * as observationsApi from '../src/services/observations';

vi.mock('../src/services/observations', async () => {
  const actual = await vi.importActual<typeof observationsApi>('../src/services/observations');
  return { ...actual, setScanBridge: vi.fn() };
});

const mocked = observationsApi as unknown as { setScanBridge: ReturnType<typeof vi.fn> };
const SCAN_ID = '33333333-3333-3333-3333-333333333333';

const BRIDGE = {
  id: '44444444-4444-4444-4444-444444444444',
  scope: 'scan' as const,
  scan_id: SCAN_ID,
  kind: 'burp' as const,
  upstream_endpoint: 'http://127.0.0.1:8080',
  enabled: true,
  created_at: '2026-12-01T10:00:00Z',
};

beforeEach(() => {
  mocked.setScanBridge.mockReset();
  mocked.setScanBridge.mockResolvedValue(BRIDGE);
});

describe('BridgeToggle', () => {
  it('disables Save until an endpoint is typed', () => {
    render(<BridgeToggle scanId={SCAN_ID} />);
    expect(screen.getByRole('button', { name: 'Save bridge' })).toBeDisabled();
  });

  it('saves the endpoint with the enabled flag and confirms', async () => {
    render(<BridgeToggle scanId={SCAN_ID} />);
    await userEvent.type(screen.getByLabelText('Burp upstream endpoint'), 'http://127.0.0.1:8080');
    await userEvent.click(screen.getByRole('button', { name: 'Save bridge' }));
    await waitFor(() => {
      expect(mocked.setScanBridge).toHaveBeenCalledWith(SCAN_ID, {
        upstream_endpoint: 'http://127.0.0.1:8080',
        enabled: true,
      });
    });
    expect(await screen.findByText(/bridge saved/i)).toBeInTheDocument();
  });

  it('sends an explicit off when the toggle is cleared', async () => {
    render(<BridgeToggle scanId={SCAN_ID} />);
    await userEvent.type(screen.getByLabelText('Burp upstream endpoint'), 'http://h:8080');
    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: 'Save bridge' }));
    await waitFor(() => {
      expect(mocked.setScanBridge).toHaveBeenCalledWith(SCAN_ID, {
        upstream_endpoint: 'http://h:8080',
        enabled: false,
      });
    });
    expect(await screen.findByText(/turned off for this scan/i)).toBeInTheDocument();
  });

  it('surfaces a malformed-endpoint refusal as a sentence', async () => {
    mocked.setScanBridge.mockRejectedValue(
      new ApiError(422, {
        type: 'about:blank',
        title: 'Unprocessable',
        status: 422,
        rule: 'bridge_endpoint_invalid',
      }),
    );
    render(<BridgeToggle scanId={SCAN_ID} />);
    await userEvent.type(screen.getByLabelText('Burp upstream endpoint'), 'not-a-url');
    await userEvent.click(screen.getByRole('button', { name: 'Save bridge' }));
    expect(await screen.findByText(/well-formed proxy URL/i)).toBeInTheDocument();
  });

  it('shows a generic failure for any other error', async () => {
    mocked.setScanBridge.mockRejectedValue(new Error('network'));
    render(<BridgeToggle scanId={SCAN_ID} />);
    await userEvent.type(screen.getByLabelText('Burp upstream endpoint'), 'http://h:8080');
    await userEvent.click(screen.getByRole('button', { name: 'Save bridge' }));
    expect(await screen.findByText(/could not be saved/i)).toBeInTheDocument();
  });
});
