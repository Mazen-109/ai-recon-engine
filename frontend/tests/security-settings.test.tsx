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
 *
 * T041 adds email and SMS, written before the screens offered them: email is disabled with
 * its reason until another factor is active (FR-032); a texted factor shows only `•• 23`
 * (FR-031); SMS setup asks for the number, and a refused number keeps the user on that
 * step; an emailed or texted code is proved like an authenticator's, with "Send another";
 * and the confirmation offers a sent code for an account whose factor sends one.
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
  sendReauthenticationCode: vi.fn(),
  regenerateRecoveryCodes: vi.fn(),
  removeFactor: vi.fn(),
}));

const mocked = factors as unknown as {
  getOverview: ReturnType<typeof vi.fn>;
  startEnrollment: ReturnType<typeof vi.fn>;
  proveEnrollment: ReturnType<typeof vi.fn>;
  reauthenticate: ReturnType<typeof vi.fn>;
  sendReauthenticationCode: ReturnType<typeof vi.fn>;
  regenerateRecoveryCodes: ReturnType<typeof vi.fn>;
  removeFactor: ReturnType<typeof vi.fn>;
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
    // Shown after any first factor, so it names none in particular (found in T041's
    // browser check, where it said "authenticator" after an SMS enrollment).
    expect(dialog).toHaveTextContent('If you lose your second factor');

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

const SMS_FACTOR = {
  kind: 'sms_code',
  proved_at: '2026-10-23T10:00:00Z',
  last_used_at: null,
  phone_last_digits: '23',
};

const SENT = {
  kind: 'sms_code',
  expires_in: 900,
  totp_secret: null,
  totp_qr_svg: null,
  code_sent: true,
};

describe('email and SMS in the overview', () => {
  it('disables email, with the reason, until another factor is active', async () => {
    mocked.getOverview.mockResolvedValue({ ...EMPTY, enrollable: ['totp', 'sms_code'] });
    renderAt('/settings/security');
    expect(await screen.findByRole('link', { name: 'Add text message codes' })).toHaveAttribute(
      'href',
      '/settings/security/enroll?kind=sms_code',
    );
    expect(screen.queryByRole('link', { name: 'Add email codes' })).not.toBeInTheDocument();
    expect(
      screen.getByText(/Add an authenticator app or text message codes first/),
    ).toBeInTheDocument();
  });

  it('offers email once another factor is active, and shows only two digits of the phone', async () => {
    mocked.getOverview.mockResolvedValue({
      ...ENROLLED,
      factors: [SMS_FACTOR],
      enrollable: ['totp', 'sms_code', 'email_code'],
    });
    renderAt('/settings/security');
    expect(await screen.findByText(/•• 23/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Add email codes' })).toHaveAttribute(
      'href',
      '/settings/security/enroll?kind=email_code',
    );
    expect(screen.getByRole('link', { name: 'Add an authenticator app' })).toBeInTheDocument();
  });
});

describe('enrolling a texted or emailed code', () => {
  it('asks for the number, sends a code to it, and proves it', async () => {
    mocked.startEnrollment.mockResolvedValue(SENT);
    mocked.proveEnrollment.mockResolvedValue({
      overview: ENROLLED,
      sessions_ended: 0,
      recovery_codes: null,
    });
    renderAt('/settings/security/enroll?kind=sms_code');
    await userEvent.type(await screen.findByLabelText('Phone number'), '+447700900123');
    await userEvent.click(screen.getByRole('button', { name: 'Send code' }));
    expect(mocked.startEnrollment).toHaveBeenCalledWith('sms_code', '+447700900123');

    await userEvent.type(await screen.findByLabelText('Code'), '482193');
    await userEvent.click(screen.getByLabelText(/recovering this account takes 7 days/));
    await userEvent.click(screen.getByRole('button', { name: 'Turn on' }));
    expect(mocked.proveEnrollment).toHaveBeenCalledWith('sms_code', '482193');
  });

  it('keeps the user on the number when it is refused', async () => {
    mocked.startEnrollment.mockRejectedValue(
      new ApiError(422, {
        type: 'about:blank',
        title: 'Unprocessable',
        status: 422,
        detail:
          'Enter the phone number in international form, starting with + and the country code.',
        error_code: 'invalid_phone_number',
      }),
    );
    renderAt('/settings/security/enroll?kind=sms_code');
    await userEvent.type(await screen.findByLabelText('Phone number'), '07700900123');
    await userEvent.click(screen.getByRole('button', { name: 'Send code' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('international form');
    expect(screen.getByLabelText('Phone number')).toHaveValue('07700900123');
    expect(screen.queryByLabelText('Code')).not.toBeInTheDocument();
  });

  it('sends an email code on request, and another on "Send another"', async () => {
    mocked.getOverview.mockResolvedValue(ENROLLED);
    mocked.startEnrollment.mockResolvedValue({ ...SENT, kind: 'email_code' });
    renderAt('/settings/security/enroll?kind=email_code');
    expect(screen.queryByLabelText('Phone number')).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: 'Send code' }));
    expect(mocked.startEnrollment).toHaveBeenCalledWith('email_code');
    await userEvent.click(await screen.findByRole('button', { name: 'Send another' }));
    expect(mocked.startEnrollment).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText('Code')).toBeInTheDocument();
  });
});

describe('the confirmation with a sent code', () => {
  it('sends a code to the phone and confirms with it', async () => {
    mocked.getOverview.mockResolvedValue({ ...ENROLLED, factors: [SMS_FACTOR] });
    mocked.startEnrollment.mockRejectedValueOnce(reauthRequired()).mockResolvedValueOnce(PENDING);
    mocked.sendReauthenticationCode.mockResolvedValue({ expires_in: 300, sends_remaining: 9 });
    mocked.reauthenticate.mockResolvedValue(undefined);
    renderAt('/settings/security/enroll?kind=totp');
    await userEvent.click(await screen.findByRole('button', { name: 'Begin setup' }));

    const dialog = await screen.findByRole('dialog', { name: "Confirm it's you" });
    await userEvent.type(within(dialog).getByLabelText('Password'), 'Recon!Engine7');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Send a code to •• 23' }));
    expect(mocked.sendReauthenticationCode).toHaveBeenCalledWith('sms_code');
    await userEvent.type(await within(dialog).findByLabelText('Authentication code'), '482193');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }));
    expect(mocked.reauthenticate).toHaveBeenCalledWith('Recon!Engine7', {
      method: 'sms_code',
      code: '482193',
    });
  });
});

describe('a new set of recovery codes', () => {
  // Phase 5: the API is T046's; no task built the button, which the shell's codes-remaining
  // notice and quickstart Scenario 5 both send the user to.
  it('asks first, since every current code stops working', async () => {
    mocked.getOverview.mockResolvedValue(ENROLLED);
    renderAt('/settings/security');
    await userEvent.click(await screen.findByRole('button', { name: 'Generate new codes' }));
    const dialog = await screen.findByRole('dialog', { name: 'Generate new recovery codes?' });
    expect(dialog).toHaveTextContent(/stop working/);
    expect(mocked.regenerateRecoveryCodes).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(mocked.regenerateRecoveryCodes).not.toHaveBeenCalled();
  });

  it('shows the new set once, the way the first set was shown', async () => {
    mocked.getOverview.mockResolvedValue(ENROLLED);
    mocked.regenerateRecoveryCodes.mockResolvedValue({ codes: CODES });
    renderAt('/settings/security');
    await userEvent.click(await screen.findByRole('button', { name: 'Generate new codes' }));
    const confirm = await screen.findByRole('dialog', { name: 'Generate new recovery codes?' });
    await userEvent.click(within(confirm).getByRole('button', { name: 'Generate' }));
    const shown = await screen.findByRole('dialog', { name: 'Save your recovery codes' });
    for (const code of CODES) expect(shown).toHaveTextContent(code);
  });

  it('is not offered without a second factor', async () => {
    renderAt('/settings/security');
    await screen.findByRole('link', { name: 'Add an authenticator app' });
    expect(screen.queryByRole('button', { name: 'Generate new codes' })).not.toBeInTheDocument();
  });
});

describe('removing a factor (Spec 005 T057; FR-021, FR-038, D13)', () => {
  const EMAIL_FACTOR = {
    kind: 'email_code',
    proved_at: '2026-10-23T10:00:00Z',
    last_used_at: null,
    phone_last_digits: null,
  };

  it('asks first, then removes it and says other devices were signed out', async () => {
    mocked.getOverview.mockResolvedValue(ENROLLED);
    mocked.removeFactor.mockResolvedValue({ ...EMPTY, sessions_ended: 2 });
    renderAt('/settings/security');
    await userEvent.click(await screen.findByRole('button', { name: 'Remove authenticator app' }));
    const dialog = await screen.findByRole('dialog', { name: 'Remove your authenticator app?' });
    expect(mocked.removeFactor).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }));
    expect(mocked.removeFactor).toHaveBeenCalledWith('totp', false);
    expect(await screen.findByText(/Other devices were signed out/)).toBeInTheDocument();
  });

  it('says email would go too, and removes both only once that is confirmed', async () => {
    mocked.getOverview.mockResolvedValue({
      ...ENROLLED,
      factors: [ENROLLED.factors[0], EMAIL_FACTOR],
    });
    mocked.removeFactor
      .mockRejectedValueOnce(
        new ApiError(409, {
          type: 'about:blank',
          title: 'Conflict',
          status: 409,
          detail:
            "Removing this also removes email codes, because email can't be your only second factor.",
          error_code: 'email_would_be_alone',
        }),
      )
      .mockResolvedValueOnce(EMPTY);
    renderAt('/settings/security');
    await userEvent.click(await screen.findByRole('button', { name: 'Remove authenticator app' }));
    const first = await screen.findByRole('dialog', { name: 'Remove your authenticator app?' });
    await userEvent.click(within(first).getByRole('button', { name: 'Remove' }));

    const cascade = await screen.findByRole('dialog', { name: 'Remove email codes too?' });
    expect(cascade).toHaveTextContent(/email can't be your only second factor/);
    await userEvent.click(within(cascade).getByRole('button', { name: 'Remove both' }));
    expect(mocked.removeFactor).toHaveBeenLastCalledWith('totp', true);
  });
});
