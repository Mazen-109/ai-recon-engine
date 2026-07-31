/**
 * Password-reset page coverage (US1).
 *
 * This page shipped in Phase 3 with **no tests at all** — 0% coverage, caught by the
 * constitution's 80% frontend gate rather than by review. It is also the
 * account-takeover primitive, so it is the last page that should have been untested.
 *
 * One route serves both halves of the journey: without a `token` query parameter it
 * requests a link, with one it sets the new password. The user only ever reaches the
 * second half by clicking the email.
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ResetPasswordPage } from '../src/pages/auth/ResetPassword';
import * as auth from '../src/services/auth';

vi.mock('../src/services/auth', async () => {
  const actual = await vi.importActual<typeof auth>('../src/services/auth');
  return {
    ...actual,
    requestPasswordReset: vi.fn(),
    confirmPasswordReset: vi.fn(),
  };
});

const mocked = auth as unknown as {
  requestPasswordReset: ReturnType<typeof vi.fn>;
  confirmPasswordReset: ReturnType<typeof vi.fn>;
};

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.restoreAllMocks());

function renderAt(search = '') {
  return render(
    <MemoryRouter initialEntries={[`/reset-password${search}`]}>
      <Routes>
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/sign-in" element={<p>signed out landing</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('requesting a link', () => {
  it('shows the request form when there is no token', () => {
    renderAt();
    expect(screen.getByRole('heading', { name: /reset your password/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument();
  });

  it('reports the same neutral outcome for any address', async () => {
    const user = userEvent.setup();
    mocked.requestPasswordReset.mockResolvedValue({ message: 'ok' });
    renderAt();

    await user.type(screen.getByLabelText(/email/i), 'someone@example.com');
    await user.click(screen.getByRole('button', { name: /send reset link/i }));

    // Must not confirm whether the account exists (FR-006).
    expect(await screen.findByText(/if that address is eligible/i)).toBeInTheDocument();
    expect(screen.getByText(/expires in 1 hour/i)).toBeInTheDocument();
  });

  it('reports the same outcome even when the request fails', async () => {
    const user = userEvent.setup();
    mocked.requestPasswordReset.mockRejectedValue({ detail: 'nope' });
    renderAt();

    await user.type(screen.getByLabelText(/email/i), 'nobody@example.com');
    await user.click(screen.getByRole('button', { name: /send reset link/i }));

    // A visible difference here would reintroduce the enumeration oracle the server
    // carefully avoids.
    expect(await screen.findByText(/if that address is eligible/i)).toBeInTheDocument();
  });
});

describe('setting a new password', () => {
  const TOKEN = `?token=${'a'.repeat(43)}`;

  it('shows the password form when a token is present', () => {
    renderAt(TOKEN);
    expect(screen.getByRole('heading', { name: /choose a new password/i })).toBeInTheDocument();
  });

  it('warns that every device will be signed out', () => {
    renderAt(TOKEN);
    expect(screen.getByText(/signs you out on every device/i)).toBeInTheDocument();
  });

  it('lists every composition requirement up front', () => {
    renderAt(TOKEN);
    for (const rule of [/8 characters/i, /uppercase/i, /lowercase/i, /digit/i, /symbol/i]) {
      expect(screen.getByText(rule)).toBeInTheDocument();
    }
  });

  it('keeps submit disabled until every rule is met', async () => {
    const user = userEvent.setup();
    renderAt(TOKEN);

    const submit = screen.getByRole('button', { name: /set new password/i });
    expect(submit).toBeDisabled();

    await user.type(screen.getByLabelText(/new password/i), 'nosymbols');
    expect(submit).toBeDisabled();

    await user.clear(screen.getByLabelText(/new password/i));
    await user.type(screen.getByLabelText(/new password/i), 'Recon!Engine7');
    expect(submit).toBeEnabled();
  });

  it('sends the token and the new password, then returns to sign-in', async () => {
    const user = userEvent.setup();
    mocked.confirmPasswordReset.mockResolvedValue({ message: 'ok' });
    renderAt(TOKEN);

    await user.type(screen.getByLabelText(/new password/i), 'Recon!Engine7');
    await user.click(screen.getByRole('button', { name: /set new password/i }));

    await waitFor(() =>
      { expect(mocked.confirmPasswordReset).toHaveBeenCalledWith('a'.repeat(43), 'Recon!Engine7'); },
    );
    expect(await screen.findByText(/signed out landing/i)).toBeInTheDocument();
  });

  it('distinguishes a breached password from a malformed one', async () => {
    const user = userEvent.setup();
    mocked.confirmPasswordReset.mockRejectedValue({
      error_code: 'password_compromised',
      detail: 'This password has appeared in a known data breach.',
    });
    renderAt(TOKEN);

    await user.type(screen.getByLabelText(/new password/i), 'Password123!');
    await user.click(screen.getByRole('button', { name: /set new password/i }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/meets every requirement/i);
    expect(alert).toHaveTextContent(/known data breach/i);
  });

  it('surfaces an expired or reused link plainly', async () => {
    const user = userEvent.setup();
    mocked.confirmPasswordReset.mockRejectedValue({
      error_code: 'invalid_token',
      detail: 'That link is invalid, expired, or has already been used.',
    });
    renderAt(TOKEN);

    await user.type(screen.getByLabelText(/new password/i), 'Recon!Engine7');
    await user.click(screen.getByRole('button', { name: /set new password/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid, expired/i);
  });
});
