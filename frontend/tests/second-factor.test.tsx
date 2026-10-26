/**
 * Spec 005 T033 — the second step of sign-in, and the hand-off to it.
 *
 * Written before `SecondFactor.tsx` existed. The states are component-states.md's:
 *
 * - reached without a challenge, the page has nothing to complete and goes to `/sign-in`;
 * - a valid code signs in and lands where the user was headed;
 * - a wrong code says so, once, in one sentence for every kind of wrong (FR-014), and
 *   clears the field for the next attempt;
 * - a tripped throttle disables the form (FR-012);
 * - an ended pending sign-in offers only the way back (FR-008);
 * - every refusal says what to do next (FR-025).
 *
 * And on the sign-in page: a challenge goes to the second step instead of the dashboard.
 *
 * T041 adds the sent codes, written before the page could send: with more than one factor
 * the user chooses how to get a code, and an SMS factor shows only `•• 23` (FR-031); an
 * emailed or texted code is sent only when asked for (FR-029), and "Send another" says how
 * many sends are left and is disabled, with the reason, once none are (FR-030).
 */

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SecondFactorPage } from '../src/pages/auth/SecondFactor';
import { SignInPage } from '../src/pages/auth/SignIn';
import * as api from '../src/services/api';
import { ApiError } from '../src/services/api';
import * as auth from '../src/services/auth';

vi.mock('../src/services/auth', async () => {
  const actual = await vi.importActual<typeof auth>('../src/services/auth');
  return { ...actual, useAuth: vi.fn() };
});

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof api>('../src/services/api');
  return { ...actual, sendSecondFactorCode: vi.fn() };
});

const mockedUseAuth = auth.useAuth as unknown as ReturnType<typeof vi.fn>;
const mockedSend = api.sendSecondFactorCode as unknown as ReturnType<typeof vi.fn>;

const CHALLENGE = {
  second_factor_required: true as const,
  methods: ['totp'],
  phone_last_digits: null,
  expires_in: 300,
  recovery_pending: false,
};

function refusal(status: number, errorCode: string, detail: string): ApiError {
  return new ApiError(status, {
    type: 'about:blank',
    title: 'Refused',
    status,
    detail,
    error_code: errorCode,
  });
}

let completeSecondFactor: ReturnType<typeof vi.fn>;
let signIn: ReturnType<typeof vi.fn>;

beforeEach(() => {
  completeSecondFactor = vi.fn();
  signIn = vi.fn();
  mockedUseAuth.mockReturnValue({
    authenticated: false,
    ready: true,
    signIn,
    completeSecondFactor,
    signOut: vi.fn(),
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

function renderStep(state: unknown = { challenge: CHALLENGE, from: '/projects' }) {
  return render(
    <MemoryRouter initialEntries={[{ pathname: '/sign-in/second-factor', state }]}>
      <Routes>
        <Route path="/sign-in/second-factor" element={<SecondFactorPage />} />
        <Route path="/sign-in" element={<p>Sign-in page</p>} />
        <Route path="/projects" element={<p>Projects page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

async function enter(code: string): Promise<void> {
  await userEvent.type(screen.getByLabelText('Authentication code'), code);
  await userEvent.click(screen.getByRole('button', { name: 'Verify' }));
}

describe('the second step', () => {
  it('goes back to sign-in when it has no challenge to complete', () => {
    renderStep(null);
    expect(screen.getByText('Sign-in page')).toBeInTheDocument();
  });

  it('signs in with a valid code and lands where the user was headed', async () => {
    completeSecondFactor.mockResolvedValue({});
    renderStep();
    await enter('482193');
    expect(completeSecondFactor).toHaveBeenCalledWith('totp', '482193');
    expect(await screen.findByText('Projects page')).toBeInTheDocument();
  });

  it('asks for six digits before sending anything', async () => {
    renderStep();
    await enter('12');
    expect(completeSecondFactor).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent('6-digit code');
  });

  it('says a wrong code was wrong, says what to do, and clears the field', async () => {
    completeSecondFactor.mockRejectedValue(
      refusal(401, 'second_factor_invalid', "That code didn't work. Check the code and try again."),
    );
    renderStep();
    await enter('000000');
    expect(await screen.findByRole('alert')).toHaveTextContent('try again');
    expect(screen.getByLabelText('Authentication code')).toHaveValue('');
  });

  it('disables the form once the throttle trips', async () => {
    completeSecondFactor.mockRejectedValue(
      refusal(429, 'rate_limited', 'Too many wrong codes. Wait before trying again.'),
    );
    renderStep();
    await enter('000000');
    expect(await screen.findByRole('alert')).toHaveTextContent('Wait');
    expect(screen.getByLabelText('Authentication code')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Verify' })).toBeDisabled();
  });

  it('offers only the way back once the pending sign-in has ended', async () => {
    completeSecondFactor.mockRejectedValue(
      refusal(401, 'pending_sign_in_invalid', 'Your sign-in timed out.'),
    );
    renderStep();
    await enter('482193');
    expect(await screen.findByRole('heading', { name: 'Sign in again' })).toBeInTheDocument();
    expect(screen.queryByLabelText('Authentication code')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to sign in' })).toHaveAttribute(
      'href',
      '/sign-in',
    );
  });
});

describe('codes sent by email or SMS', () => {
  const EVERY = {
    ...CHALLENGE,
    methods: ['totp', 'sms_code', 'email_code'],
    phone_last_digits: '23',
  };
  const EMAIL_ONLY = { ...CHALLENGE, methods: ['email_code'] };

  it('offers each factor the account holds, showing only the last two digits of the phone', () => {
    renderStep({ challenge: EVERY });
    const choice = screen.getByRole('group', { name: 'How do you want to get your code?' });
    expect(within(choice).getByLabelText('Authenticator app')).toBeChecked();
    expect(within(choice).getByLabelText('Text message to •• 23')).toBeInTheDocument();
    expect(within(choice).getByLabelText('Email')).toBeInTheDocument();
  });

  it('shows no choice when there is only one way', () => {
    renderStep({ challenge: EMAIL_ONLY });
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
  });

  it('sends nothing until asked, then asks for the code that was sent', async () => {
    mockedSend.mockResolvedValue({ expires_in: 300, sends_remaining: 2 });
    completeSecondFactor.mockResolvedValue({});
    renderStep({ challenge: EMAIL_ONLY, from: '/projects' });
    expect(mockedSend).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('Authentication code')).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Send a code to your email' }));
    expect(mockedSend).toHaveBeenCalledWith('email_code');
    expect(await screen.findByText(/expires in 5 minutes/)).toBeInTheDocument();
    await enter('482193');
    expect(completeSecondFactor).toHaveBeenCalledWith('email_code', '482193');
    expect(await screen.findByText('Projects page')).toBeInTheDocument();
  });

  it('sends by text to the chosen phone', async () => {
    mockedSend.mockResolvedValue({ expires_in: 300, sends_remaining: 2 });
    renderStep({ challenge: EVERY });
    await userEvent.click(screen.getByLabelText('Text message to •• 23'));
    await userEvent.click(screen.getByRole('button', { name: 'Send a code to •• 23' }));
    expect(mockedSend).toHaveBeenCalledWith('sms_code');
  });

  it('says how many more can be sent, and stops at none with the reason', async () => {
    mockedSend
      .mockResolvedValueOnce({ expires_in: 300, sends_remaining: 1 })
      .mockResolvedValueOnce({ expires_in: 300, sends_remaining: 0 });
    renderStep({ challenge: EMAIL_ONLY });
    await userEvent.click(screen.getByRole('button', { name: 'Send a code to your email' }));
    const again = await screen.findByRole('button', { name: 'Send another (1 left)' });
    await userEvent.click(again);
    expect(mockedSend).toHaveBeenCalledTimes(2);
    expect(await screen.findByRole('button', { name: /Send another/ })).toBeDisabled();
    expect(screen.getByText(/No more codes can be sent for this sign-in/)).toBeInTheDocument();
  });

  it('says what to do when sending is refused, and keeps the field', async () => {
    mockedSend
      .mockResolvedValueOnce({ expires_in: 300, sends_remaining: 2 })
      .mockRejectedValueOnce(
        refusal(
          429,
          'rate_limited',
          'Too many codes have been sent. Wait before asking for another.',
        ),
      );
    renderStep({ challenge: EMAIL_ONLY });
    await userEvent.click(screen.getByRole('button', { name: 'Send a code to your email' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Send another (2 left)' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Wait before asking');
    expect(screen.getByRole('button', { name: /Send another/ })).toBeDisabled();
    expect(screen.getByLabelText('Authentication code')).toBeEnabled();
  });
});

describe('the sign-in page', () => {
  it('goes to the second step when the password step returns a challenge', async () => {
    signIn.mockResolvedValue({ kind: 'second_factor', challenge: CHALLENGE });
    render(
      <MemoryRouter initialEntries={['/sign-in']}>
        <Routes>
          <Route path="/sign-in" element={<SignInPage />} />
          <Route path="/sign-in/second-factor" element={<SecondFactorPage />} />
        </Routes>
      </MemoryRouter>,
    );
    await userEvent.type(screen.getByLabelText('Email address'), 'owner@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'Recon!Engine7');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('heading', { name: 'Enter your code' })).toBeInTheDocument();
  });
});
