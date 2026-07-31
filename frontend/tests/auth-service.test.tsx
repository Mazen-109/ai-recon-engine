/**
 * Auth context and problem-detail helpers (US1).
 *
 * `describeProblem` and `problemCode` decide what a user is told when something fails, so
 * their edge cases matter more than their happy paths: an `ApiError` wraps its detail one
 * level down, and a thrown value that is not a problem document at all must still produce
 * a sentence rather than "undefined".
 *
 * `AuthProvider` carries the cold-load behaviour — the access token lives only in memory,
 * so on a fresh page load the refresh cookie is the only thing that can restore a session.
 */

import type React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../src/services/api';
import * as apiModule from '../src/services/api';
import { AuthProvider, describeProblem, problemCode, useAuth } from '../src/services/auth';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    bootstrap: vi.fn(),
    login: vi.fn(),
    logout: vi.fn(),
    getAccessToken: vi.fn(() => null),
    onAuthChange: vi.fn(() => () => undefined),
  };
});

const mocked = apiModule as unknown as {
  bootstrap: ReturnType<typeof vi.fn>;
  login: ReturnType<typeof vi.fn>;
  logout: ReturnType<typeof vi.fn>;
};

beforeEach(() => {
  vi.clearAllMocks();
  mocked.bootstrap.mockResolvedValue(false);
});

afterEach(() => vi.restoreAllMocks());

describe('describeProblem', () => {
  it('reads the detail from a plain problem document', () => {
    expect(describeProblem({ detail: 'Something specific.' })).toBe('Something specific.');
  });

  it('unwraps an ApiError', () => {
    const error = new ApiError(409, {
      type: 'about:blank',
      title: 'Conflict',
      status: 409,
      detail: 'Already exists.',
    });
    expect(describeProblem(error)).toBe('Already exists.');
  });

  it('joins field errors when present', () => {
    const message = describeProblem({
      errors: [
        { field: 'name', message: 'Too long.' },
        { field: 'email', message: 'Invalid.' },
      ],
    });
    expect(message).toContain('Too long.');
    expect(message).toContain('Invalid.');
  });

  it('falls back to a usable sentence for a non-problem value', () => {
    // Never "undefined" on screen, whatever was thrown.
    expect(describeProblem(undefined)).toMatch(/went wrong/i);
    expect(describeProblem(new Error('raw'))).toMatch(/went wrong/i);
  });
});

describe('problemCode', () => {
  it('reads the code from an ApiError', () => {
    const error = new ApiError(429, {
      type: 'about:blank',
      title: 'Too Many Requests',
      status: 429,
      error_code: 'rate_limited',
    });
    expect(problemCode(error)).toBe('rate_limited');
  });

  it('reads the code from a plain object', () => {
    expect(problemCode({ error_code: 'conflict' })).toBe('conflict');
  });

  it('returns undefined when there is no code', () => {
    expect(problemCode({})).toBeUndefined();
    expect(problemCode(undefined)).toBeUndefined();
  });
});

function Probe(): React.JSX.Element {
  const { authenticated, ready, signIn, signOut } = useAuth();
  return (
    <div>
      <p>{ready ? 'ready' : 'checking'}</p>
      <p>{authenticated ? 'signed in' : 'signed out'}</p>
      <button type="button" onClick={() => void signIn('a@b.com', 'Recon!Engine7')}>
        sign in
      </button>
      <button type="button" onClick={() => void signOut()}>
        sign out
      </button>
    </div>
  );
}

describe('AuthProvider', () => {
  it('attempts a silent restore on cold load', async () => {
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    // The access token only ever lived in memory, so the refresh cookie is the only
    // thing that can restore a session after a reload.
    await waitFor(() => { expect(mocked.bootstrap).toHaveBeenCalled(); });
    expect(await screen.findByText('ready')).toBeInTheDocument();
  });

  it('reports signed in when the restore succeeds', async () => {
    mocked.bootstrap.mockResolvedValue(true);
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    expect(await screen.findByText('signed in')).toBeInTheDocument();
  });

  it('reports signed out when the restore fails', async () => {
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    expect(await screen.findByText('signed out')).toBeInTheDocument();
  });

  it('signs in and out through the API layer', async () => {
    const user = userEvent.setup();
    mocked.login.mockResolvedValue({ access_token: 't', token_type: 'Bearer', expires_in: 900 });
    mocked.logout.mockResolvedValue(undefined);

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await screen.findByText('ready');

    await user.click(screen.getByRole('button', { name: 'sign in' }));
    await waitFor(() => { expect(mocked.login).toHaveBeenCalledWith('a@b.com', 'Recon!Engine7'); });
    expect(await screen.findByText('signed in')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'sign out' }));
    await waitFor(() => { expect(mocked.logout).toHaveBeenCalled(); });
    expect(await screen.findByText('signed out')).toBeInTheDocument();
  });

  it('refuses to be used outside a provider', () => {
    // A missing provider is a wiring bug; failing loudly beats silently reporting
    // every visitor as signed out.
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    expect(() => render(<Probe />)).toThrow(/AuthProvider/);
    quiet.mockRestore();
  });
});
