/**
 * T081 — auth flow tests against a mocked API.
 *
 * These cover the behaviours that are specific to *this* product's policy rather than
 * generic form mechanics: the live password-requirement checklist, the distinct
 * breached-password message, the resend affordance on an unconfirmed account, and the
 * throttle countdown. Each is a place where a plausible simplification would quietly
 * make the UI lie about what the server did.
 */

import type React from 'react';
import { StrictMode } from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ConfirmEmailPage } from '../src/pages/auth/ConfirmEmail';
import { RegisterPage } from '../src/pages/auth/Register';
import { SignInPage } from '../src/pages/auth/SignIn';
import * as auth from '../src/services/auth';

vi.mock('../src/services/auth', async () => {
  const actual = await vi.importActual<typeof auth>('../src/services/auth');
  return {
    ...actual,
    register: vi.fn(),
    confirmEmail: vi.fn(),
    resendConfirmation: vi.fn(),
    useAuth: vi.fn(),
  };
});

const mocked = auth as unknown as {
  register: ReturnType<typeof vi.fn>;
  confirmEmail: ReturnType<typeof vi.fn>;
  resendConfirmation: ReturnType<typeof vi.fn>;
  useAuth: ReturnType<typeof vi.fn>;
};

beforeEach(() => {
  vi.clearAllMocks();
  mocked.useAuth.mockReturnValue({
    authenticated: false,
    ready: true,
    signIn: vi.fn(),
    signOut: vi.fn(),
  });
});

afterEach(() => vi.restoreAllMocks());

function renderAt(path: string, element: React.JSX.Element) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={path.split('?')[0]} element={element} />
        <Route path="*" element={element} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('registration password requirements', () => {
  it('shows every requirement before the user types', () => {
    renderAt('/register', <RegisterPage />);
    expect(screen.getByText(/At least 8 characters/)).toBeInTheDocument();
    expect(screen.getByText(/An uppercase letter/)).toBeInTheDocument();
    expect(screen.getByText(/A lowercase letter/)).toBeInTheDocument();
    expect(screen.getByText(/A digit/)).toBeInTheDocument();
    expect(screen.getByText(/A symbol/)).toBeInTheDocument();
  });

  it('ticks requirements off as they are met', async () => {
    const user = userEvent.setup();
    renderAt('/register', <RegisterPage />);

    await user.type(screen.getByLabelText(/password/i), 'Recon!Engine7');

    const items = screen.getAllByRole('listitem');
    expect(items.every((li) => li.getAttribute('data-met') === 'true')).toBe(true);
  });

  it('keeps submit disabled while any requirement is unmet', async () => {
    const user = userEvent.setup();
    renderAt('/register', <RegisterPage />);

    await user.type(screen.getByLabelText(/email/i), 'someone@example.com');
    await user.type(screen.getByLabelText(/password/i), 'nosymbolsordigits');

    expect(screen.getByRole('button', { name: /create account/i })).toBeDisabled();
  });
});

describe('registration outcomes', () => {
  it('shows a neutral confirmation that does not reveal whether the address existed', async () => {
    const user = userEvent.setup();
    mocked.register.mockResolvedValue({ message: 'ok' });
    renderAt('/register', <RegisterPage />);

    await user.type(screen.getByLabelText(/email/i), 'someone@example.com');
    await user.type(screen.getByLabelText(/password/i), 'Recon!Engine7');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    expect(await screen.findByText(/check your inbox/i)).toBeInTheDocument();
    expect(screen.getByText(/if that address is eligible/i)).toBeInTheDocument();
  });

  it('distinguishes a breached password from a malformed one', async () => {
    const user = userEvent.setup();
    mocked.register.mockRejectedValue({
      error_code: 'password_compromised',
      detail: 'This password has appeared in a known data breach.',
    });
    renderAt('/register', <RegisterPage />);

    await user.type(screen.getByLabelText(/email/i), 'someone@example.com');
    await user.type(screen.getByLabelText(/password/i), 'Password123!');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    // The user met every stated rule, so the message must say why it was still
    // refused rather than implying the format was wrong.
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/known data breach/i);
    expect(alert).toHaveTextContent(/meets every requirement/i);
  });
});

describe('sign in', () => {
  it('offers to resend confirmation for an unconfirmed account', async () => {
    const user = userEvent.setup();
    mocked.useAuth.mockReturnValue({
      authenticated: false,
      ready: true,
      signIn: vi.fn().mockRejectedValue({
        error_code: 'email_not_confirmed',
        detail: 'Confirm your email address before signing in.',
      }),
      signOut: vi.fn(),
    });
    mocked.resendConfirmation.mockResolvedValue({ message: 'ok' });

    renderAt('/sign-in', <SignInPage />);
    await user.type(screen.getByLabelText(/email/i), 'someone@example.com');
    await user.type(screen.getByLabelText(/password/i), 'Recon!Engine7');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    const resend = await screen.findByRole('button', { name: /send a new confirmation link/i });
    await user.click(resend);
    await waitFor(() => { expect(mocked.resendConfirmation).toHaveBeenCalledWith('someone@example.com'); });
  });

  /**
   * The form sets `noValidate` so it can present its own errors, which means an empty
   * submit used to reach the API. It did, and the server's schema error came back word for
   * word: "value is not a valid email address: An email address must have an @-sign.
   * String should have at least 1 character" — two Pydantic internals shown to someone who
   * pressed Sign in on an empty form. Seen on screen 2026-08-06.
   *
   * The button stays enabled deliberately, so the assertion is that the *request* is never
   * made, not that the control is dead.
   */
  it('refuses an empty submit locally instead of quoting the server schema', async () => {
    const user = userEvent.setup();
    const signIn = vi.fn();
    mocked.useAuth.mockReturnValue({ authenticated: false, ready: true, signIn, signOut: vi.fn() });

    renderAt('/sign-in', <SignInPage />);
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /enter your email address and password/i,
    );
    expect(signIn).not.toHaveBeenCalled();
    expect(screen.queryByText(/@-sign/i)).not.toBeInTheDocument();
  });

  it('shows how long to wait when throttled and disables submit', async () => {
    const user = userEvent.setup();
    mocked.useAuth.mockReturnValue({
      authenticated: false,
      ready: true,
      signIn: vi.fn().mockRejectedValue({
        error_code: 'rate_limited',
        retry_after: 900,
        detail: 'Too many sign-in attempts.',
      }),
      signOut: vi.fn(),
    });

    renderAt('/sign-in', <SignInPage />);
    await user.type(screen.getByLabelText(/email/i), 'someone@example.com');
    await user.type(screen.getByLabelText(/password/i), 'Wrong!Pass9');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/15 minutes/i);
    await waitFor(() =>
      { expect(screen.getByRole('button', { name: /^sign in$/i })).toBeDisabled(); },
    );
  });
});

describe('email confirmation', () => {
  it('offers a resend when the link has already been used', async () => {
    mocked.confirmEmail.mockRejectedValue({
      detail: 'That link is invalid, expired, or has already been used.',
    });

    render(
      <MemoryRouter initialEntries={['/confirm-email?token=' + 'a'.repeat(43)]}>
        <Routes>
          <Route path="/confirm-email" element={<ConfirmEmailPage />} />
        </Routes>
      </MemoryRouter>,
    );

    // Expired, consumed, and unknown are indistinguishable by design, so one
    // recovery path has to cover all three.
    expect(await screen.findByText(/did not work/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /send a new link/i })).toBeInTheDocument();
  });

  it('confirms successfully with a valid token', async () => {
    mocked.confirmEmail.mockResolvedValue({ message: 'ok' });

    render(
      <MemoryRouter initialEntries={['/confirm-email?token=' + 'b'.repeat(43)]}>
        <Routes>
          <Route path="/confirm-email" element={<ConfirmEmailPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText(/email confirmed/i)).toBeInTheDocument();
  });

  /**
   * The link is single-use, so redeeming it twice spends a valid token and the second
   * answer is a 400. Found in a browser on 2026-08-06: under StrictMode's deliberate
   * double-mount two redemptions raced, and the screen showed whichever landed last — a
   * first-use link reported "That link did not work" on an account the same page load had
   * just confirmed. Verified against the database, which said `email_confirmed_at` was set.
   *
   * `<StrictMode>` here rather than a manual rerender: it reproduces the exact mount /
   * unmount / remount React performs in development, which is what a `useState` guard would
   * miss and the ref survives.
   */
  it('redeems a single-use token once, even across the StrictMode double mount', async () => {
    mocked.confirmEmail.mockResolvedValue({ message: 'ok' });
    const token = 'c'.repeat(43);

    render(
      <StrictMode>
        <MemoryRouter initialEntries={['/confirm-email?token=' + token]}>
          <Routes>
            <Route path="/confirm-email" element={<ConfirmEmailPage />} />
          </Routes>
        </MemoryRouter>
      </StrictMode>,
    );

    expect(await screen.findByText(/email confirmed/i)).toBeInTheDocument();
    expect(mocked.confirmEmail).toHaveBeenCalledTimes(1);
    expect(mocked.confirmEmail).toHaveBeenCalledWith(token);
  });
});
