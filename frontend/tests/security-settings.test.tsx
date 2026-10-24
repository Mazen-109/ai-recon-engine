/**
 * Spec 005 T034 — the security settings: the overview, enrolling an authenticator, the
 * recovery codes shown once, and the five-minute confirmation.
 *
 * Written before the screens existed. What is asserted is what would hurt if it went
 * wrong, more than layout:
 *
 * - the secret and QR appear only after the user asks to begin (FR-002), and the proof
 *   cannot be sent without the recovery acknowledgement (FR-028);
 * - the recovery codes are shown once, in a dialog that cannot be left until the user
 *   says they saved them (FR-004);
 * - a `reauthentication_required` refusal opens the confirmation and the change is retried
 *   once it succeeds (FR-003, D7), with no second prompt.
 */

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EnrollFactorPage } from '../src/pages/settings/EnrollFactor';
import { SecurityPage } from '../src/pages/settings/Security';
import { ApiError } from '../src/services/api';
import * as factors from '../src/services/factors';

vi.mock('../src/services/factors', () => ({
  getOverview: vi.fn(),
  startEnrollment: vi.fn(),
  proveEnrollment: vi.fn(),
  reauthenticate: vi.fn(),
}));

const mocked = factors as unknown as {
  getOverview: ReturnType<typeof vi.fn>;
  startEnrollment: ReturnType<typeof vi.fn>;
  proveEnrollment: ReturnType<typeof vi.fn>;
  reauthenticate: ReturnType<typeof vi.fn>;
};

const EMPTY = {
  factors: [],
  recovery_codes_remaining: 0,
  recovery: null,
  enrollable: ['totp'],
};

const ENROLLED = {
  factors: [
    {
      kind: 'totp',
      proved_at: '2026-10-23T10:00:00Z',
      last_used_at: null,
      phone_last_digits: null,
    },
  ],
  recovery_codes_remaining: 10,
  recovery: null,
  enrollable: ['totp'],
};

const PENDING = {
  kind: 'totp',
  expires_in: 900,
  totp_secret: 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP',
  totp_qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
  code_sent: false,
};

const CODES = Array.from({ length: 10 }, (_, i) => `ABCDE-${String(10000 + i)}`);

function reauthRequired(): ApiError {
  return new ApiError(403, {
    type: 'about:blank',
    title: 'Forbidden',
    status: 403,
    detail: 'Confirm your password to change your security settings.',
    error_code: 'reauthentication_required',
  });
}

beforeEach(() => {
  mocked.getOverview.mockResolvedValue(EMPTY);
});

afterEach(() => {
  vi.clearAllMocks();
});

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/settings/security" element={<SecurityPage />} />
        <Route path="/settings/security/enroll" element={<EnrollFactorPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('the security overview', () => {
  it('offers an authenticator when there is none', async () => {
    renderAt('/settings/security');
    const add = await screen.findByRole('link', { name: 'Add an authenticator app' });
    expect(add).toHaveAttribute('href', '/settings/security/enroll?kind=totp');
  });

  it('lists an active authenticator and the codes that remain', async () => {
    mocked.getOverview.mockResolvedValue(ENROLLED);
    renderAt('/settings/security');
    expect(await screen.findByText('Authenticator app')).toBeInTheDocument();
    expect(screen.getByText(/10 of 10 recovery codes unused/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Replace' })).toHaveAttribute(
      'href',
      '/settings/security/enroll?kind=totp',
    );
  });
});

describe('enrolling an authenticator', () => {
  async function begin(): Promise<void> {
    renderAt('/settings/security/enroll?kind=totp');
    await userEvent.click(await screen.findByRole('button', { name: 'Begin setup' }));
  }

  it('shows nothing secret until the user begins', async () => {
    mocked.startEnrollment.mockResolvedValue(PENDING);
    renderAt('/settings/security/enroll?kind=totp');
    await screen.findByRole('button', { name: 'Begin setup' });
    expect(mocked.startEnrollment).not.toHaveBeenCalled();
    expect(screen.queryByText(PENDING.totp_secret)).not.toBeInTheDocument();
  });

  it('shows the QR code and the secret once begun', async () => {
    mocked.startEnrollment.mockResolvedValue(PENDING);
    await begin();
    expect(mocked.startEnrollment).toHaveBeenCalledWith('totp');
    expect(await screen.findByText(PENDING.totp_secret)).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /QR code/ })).toBeInTheDocument();
  });

  it('cannot activate until the recovery terms are acknowledged', async () => {
    mocked.startEnrollment.mockResolvedValue(PENDING);
    await begin();
    await userEvent.type(await screen.findByLabelText('Authentication code'), '482193');
    const activate = screen.getByRole('button', { name: 'Turn on' });
    expect(activate).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/recovering this account takes 7 days/));
    expect(activate).toBeEnabled();
  });

  it('shows the recovery codes once, and only lets the user leave after saving them', async () => {
    mocked.startEnrollment.mockResolvedValue(PENDING);
    mocked.proveEnrollment.mockResolvedValue({
      overview: ENROLLED,
      sessions_ended: 1,
      recovery_codes: CODES,
    });
    await begin();
    await userEvent.type(await screen.findByLabelText('Authentication code'), '482193');
    await userEvent.click(screen.getByLabelText(/recovering this account takes 7 days/));
    await userEvent.click(screen.getByRole('button', { name: 'Turn on' }));

    const dialog = await screen.findByRole('dialog', { name: 'Save your recovery codes' });
    for (const code of CODES) expect(dialog).toHaveTextContent(code);

    const done = screen.getByRole('button', { name: 'Done' });
    expect(done).toBeDisabled();
    await userEvent.keyboard('{Escape}');
    expect(screen.getByRole('dialog', { name: 'Save your recovery codes' })).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText("I've saved these codes somewhere safe"));
    expect(done).toBeEnabled();
  });

  it('says a wrong code was wrong and keeps the setup open', async () => {
    mocked.startEnrollment.mockResolvedValue(PENDING);
    mocked.proveEnrollment.mockRejectedValue(
      new ApiError(401, {
        type: 'about:blank',
        title: 'Unauthorized',
        status: 401,
        detail: "That code didn't work.",
        error_code: 'second_factor_invalid',
      }),
    );
    await begin();
    await userEvent.type(await screen.findByLabelText('Authentication code'), '000000');
    await userEvent.click(screen.getByLabelText(/recovering this account takes 7 days/));
    await userEvent.click(screen.getByRole('button', { name: 'Turn on' }));
    expect(await screen.findByRole('alert')).toHaveTextContent("didn't work");
    expect(screen.getByText(PENDING.totp_secret)).toBeInTheDocument();
  });
});

describe('the five-minute confirmation', () => {
  it('asks for the password, then retries the change once', async () => {
    mocked.startEnrollment.mockRejectedValueOnce(reauthRequired()).mockResolvedValueOnce(PENDING);
    mocked.reauthenticate.mockResolvedValue(undefined);
    renderAt('/settings/security/enroll?kind=totp');
    await userEvent.click(await screen.findByRole('button', { name: 'Begin setup' }));

    const dialog = await screen.findByRole('dialog', { name: "Confirm it's you" });
    expect(dialog).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Password'), 'Recon!Engine7');
    await userEvent.click(screen.getByRole('button', { name: 'Confirm' }));

    expect(mocked.reauthenticate).toHaveBeenCalledWith('Recon!Engine7', undefined);
    expect(await screen.findByText(PENDING.totp_secret)).toBeInTheDocument();
    expect(mocked.startEnrollment).toHaveBeenCalledTimes(2);
  });

  it('asks for a code too once a factor is active', async () => {
    mocked.getOverview.mockResolvedValue(ENROLLED);
    mocked.startEnrollment.mockRejectedValueOnce(reauthRequired()).mockResolvedValueOnce(PENDING);
    mocked.reauthenticate.mockResolvedValue(undefined);
    renderAt('/settings/security/enroll?kind=totp');
    await userEvent.click(await screen.findByRole('button', { name: 'Begin setup' }));

    const dialog = await screen.findByRole('dialog', { name: "Confirm it's you" });
    await userEvent.type(within(dialog).getByLabelText('Password'), 'Recon!Engine7');
    await userEvent.type(within(dialog).getByLabelText('Authentication code'), '482193');
    await userEvent.click(screen.getByRole('button', { name: 'Confirm' }));

    expect(mocked.reauthenticate).toHaveBeenCalledWith('Recon!Engine7', {
      method: 'totp',
      code: '482193',
    });
  });
});
