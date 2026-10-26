/**
 * Spec 005 T050 — recovery from the sign-in side: a recovery code at the second step, and
 * delayed recovery started from it and cancelled from its announcement link.
 *
 * Written before any of it existed. The states are component-states.md's:
 *
 * - **a recovery code** is a method like any factor, its field accepts the code as people
 *   copy it, and signing in with one carries how many remain to where the user lands (D10);
 * - **a pending recovery** is announced on the second step, which says that signing in
 *   with a factor cancels it (FR-036);
 * - **having lost everything**, the user can start a recovery from the second step, is told
 *   what happens first, and then when it takes effect; nothing signs them in (FR-033);
 * - **the cancel link** is redeemed once per token and answers every token with the same
 *   sentence, so the page reveals nothing (contract).
 */

import { render, screen } from '@testing-library/react';
import type { JSX } from 'react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { CancelRecoveryPage } from '../src/pages/auth/CancelRecovery';
import { SecondFactorPage } from '../src/pages/auth/SecondFactor';
import { StartRecoveryPage } from '../src/pages/auth/StartRecovery';
import * as api from '../src/services/api';
import * as auth from '../src/services/auth';

vi.mock('../src/services/auth', async () => {
  const actual = await vi.importActual<typeof auth>('../src/services/auth');
  return { ...actual, useAuth: vi.fn() };
});

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof api>('../src/services/api');
  return {
    ...actual,
    sendSecondFactorCode: vi.fn(),
    startRecovery: vi.fn(),
    cancelRecoveryByLink: vi.fn(),
  };
});

const mockedUseAuth = auth.useAuth as unknown as ReturnType<typeof vi.fn>;
const mockedApi = api as unknown as {
  startRecovery: ReturnType<typeof vi.fn>;
  cancelRecoveryByLink: ReturnType<typeof vi.fn>;
};

const CHALLENGE = {
  second_factor_required: true as const,
  methods: ['totp', 'recovery_code'],
  phone_last_digits: null,
  expires_in: 300,
  recovery_pending: false,
};

let completeSecondFactor: ReturnType<typeof vi.fn>;

beforeEach(() => {
  completeSecondFactor = vi.fn();
  mockedUseAuth.mockReturnValue({
    authenticated: false,
    ready: true,
    signIn: vi.fn(),
    completeSecondFactor,
    signOut: vi.fn(),
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

/** Where the user lands, showing what the second step handed over. */
function Landing(): JSX.Element {
  const location = useLocation();
  return <p>Landed with {JSON.stringify(location.state)}</p>;
}

function renderAt(path: string, state?: unknown) {
  const [pathname = '/', query] = path.split('?');
  const search = query === undefined ? '' : `?${query}`;
  return render(
    <MemoryRouter initialEntries={[{ pathname, search, state }]}>
      <Routes>
        <Route path="/sign-in/second-factor" element={<SecondFactorPage />} />
        <Route path="/sign-in/recover" element={<StartRecoveryPage />} />
        <Route path="/recovery/cancel" element={<CancelRecoveryPage />} />
        <Route path="/sign-in" element={<p>Sign-in page</p>} />
        <Route path="/projects" element={<Landing />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('a recovery code at the second step', () => {
  it('is offered beside the factors and takes the code as it was copied', async () => {
    completeSecondFactor.mockResolvedValue({
      recovery_codes_remaining: 9,
      recovery_cancelled: false,
    });
    renderAt('/sign-in/second-factor', { challenge: CHALLENGE, from: '/projects' });
    await userEvent.click(screen.getByLabelText('Use a recovery code'));
    await userEvent.type(screen.getByLabelText('Recovery code'), 'abcde fghjk');
    await userEvent.click(screen.getByRole('button', { name: 'Verify' }));
    expect(completeSecondFactor).toHaveBeenCalledWith('recovery_code', 'abcde fghjk');
  });

  it('carries how many remain to where the user lands', async () => {
    completeSecondFactor.mockResolvedValue({
      recovery_codes_remaining: 9,
      recovery_cancelled: false,
    });
    renderAt('/sign-in/second-factor', { challenge: CHALLENGE, from: '/projects' });
    await userEvent.click(screen.getByLabelText('Use a recovery code'));
    await userEvent.type(screen.getByLabelText('Recovery code'), 'ABCDE-FGHJK');
    await userEvent.click(screen.getByRole('button', { name: 'Verify' }));
    expect(await screen.findByText(/"recoveryCodesRemaining":9/)).toBeInTheDocument();
  });
});

describe('a pending recovery at the second step', () => {
  it('is announced, with what cancels it', () => {
    renderAt('/sign-in/second-factor', { challenge: { ...CHALLENGE, recovery_pending: true } });
    expect(
      screen.getByText(
        /A recovery of this account is pending. Signing in with your factor cancels it./,
      ),
    ).toBeInTheDocument();
  });
});

describe('starting a delayed recovery', () => {
  it('is reached from the second step', async () => {
    renderAt('/sign-in/second-factor', { challenge: CHALLENGE });
    await userEvent.click(
      screen.getByRole('link', { name: "I've lost my factor and my recovery codes" }),
    );
    expect(
      await screen.findByRole('heading', { name: 'Recover your account' }),
    ).toBeInTheDocument();
  });

  it('needs the sign-in it was reached from', () => {
    renderAt('/sign-in/recover');
    expect(screen.getByText('Sign-in page')).toBeInTheDocument();
  });

  it('explains first, then says when it takes effect, and signs nobody in', async () => {
    mockedApi.startRecovery.mockResolvedValue({
      started_at: '2026-10-25T10:00:00Z',
      effective_at: '2026-11-01T10:00:00Z',
    });
    renderAt('/sign-in/recover', { challenge: CHALLENGE });
    expect(screen.getByText(/7 days/)).toBeInTheDocument();
    expect(mockedApi.startRecovery).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'Start recovery' }));
    expect(await screen.findByText(/Recovery takes effect on/)).toBeInTheDocument();
    expect(completeSecondFactor).not.toHaveBeenCalled();
  });
});

describe('the cancel link', () => {
  const SENTENCE =
    'If a recovery was pending for this link, it is cancelled. Your second factor is unchanged.';

  it('redeems the token once and says the one sentence', async () => {
    mockedApi.cancelRecoveryByLink.mockResolvedValue({ message: SENTENCE });
    renderAt('/recovery/cancel?token=org.secret');
    expect(await screen.findByText(SENTENCE)).toBeInTheDocument();
    expect(mockedApi.cancelRecoveryByLink).toHaveBeenCalledTimes(1);
    expect(mockedApi.cancelRecoveryByLink).toHaveBeenCalledWith('org.secret');
  });

  it('says the same sentence without a token, and sends nothing', () => {
    renderAt('/recovery/cancel');
    expect(screen.getByText(SENTENCE)).toBeInTheDocument();
    expect(mockedApi.cancelRecoveryByLink).not.toHaveBeenCalled();
  });
});
