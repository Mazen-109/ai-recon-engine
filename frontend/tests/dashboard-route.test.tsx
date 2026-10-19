/**
 * T175 — US3 scenario 5: a signed-out visitor asking for the dashboard is sent to sign in
 * and returned to the dashboard afterwards.
 *
 * The machinery already exists from T050 — `RequireAuth` navigates to `/sign-in` carrying
 * `state.from`, and `SignIn` reads it back on success. What had no test was that the
 * **dashboard route in particular** participates. That distinction matters: the guard is
 * applied per route, so `/` could be left unwrapped, or wrapped without the state, and
 * every existing guard test would still pass because they assert on `/projects`.
 *
 * The return trip is exercised through the real `App` rather than a hand-built harness.
 * `App` owns the `authenticated` state that both the guard and the post-sign-in navigation
 * depend on, so a harness that passes `authenticated` as a fixed prop cannot show the
 * transition at all — it would assert the redirect and quietly skip the return, which is
 * the half that was untested. jsdom starts at `/`, which is the route under test.
 *
 * The guard is a usability control, not a security one. The server authorizes every
 * request regardless, so these assertions are about not losing the user's place.
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { App } from '../src/App';
import { AppRoutes } from '../src/routes';
import * as accountModule from '../src/services/account';
import * as apiModule from '../src/services/api';
import { AuthProvider } from '../src/services/auth';
import * as dashboardModule from '../src/services/dashboard';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    login: vi.fn(),
    bootstrap: vi.fn(),
    onAuthChange: vi.fn(() => () => undefined),
    getAccessToken: vi.fn(() => null),
  };
});

vi.mock('../src/services/dashboard', async () => {
  const actual = await vi.importActual<typeof dashboardModule>('../src/services/dashboard');
  return { ...actual, fetchDashboardSummary: vi.fn() };
});

// T023 — the same reason the dashboard is mocked above: `WorkspaceShell` now wraps every
// protected route and reads `/me` for the tenant readout, so rendering the router
// authenticated would otherwise reach the network.
vi.mock('../src/services/account', async () => {
  const actual = await vi.importActual<typeof accountModule>('../src/services/account');
  return { ...actual, fetchCurrentUser: vi.fn() };
});

const mockedApi = apiModule as unknown as {
  login: ReturnType<typeof vi.fn>;
  bootstrap: ReturnType<typeof vi.fn>;
  onAuthChange: ReturnType<typeof vi.fn>;
};

const mockedDashboard = dashboardModule as unknown as {
  fetchDashboardSummary: ReturnType<typeof vi.fn>;
};

const mockedAccount = accountModule as unknown as {
  fetchCurrentUser: ReturnType<typeof vi.fn>;
};

const ME = {
  id: '11111111-1111-1111-1111-111111111111',
  email: 'consultant@example.com',
  display_name: 'Sam Rivera',
  status: 'active' as const,
  timezone: 'Europe/London',
  created_at: '2026-07-01T10:00:00Z',
  organization: {
    id: '22222222-2222-2222-2222-222222222222',
    name: 'Acme Security',
    slug: 'acme-security',
    role: 'owner' as const,
  },
};

const EMPTY_SUMMARY = {
  projects: { state: 'available' as const, total: 0, active: 0, archived: 0, recent: [] },
  recent_activity: [],
  scans: {
    state: 'available' as const,
    active_count: 0,
    recent: [],
    blocked_count_30d: 0,
    failed_count_30d: 0,
  },
  findings: { state: 'unavailable' as const, reason: 'not_yet_implemented' as const },
};

beforeEach(() => {
  vi.clearAllMocks();
  // A cold load with no valid refresh cookie: the restore settles unauthenticated.
  mockedApi.bootstrap.mockResolvedValue(false);
  mockedApi.onAuthChange.mockReturnValue(() => undefined);
  mockedDashboard.fetchDashboardSummary.mockResolvedValue(EMPTY_SUMMARY);
  mockedAccount.fetchCurrentUser.mockResolvedValue(ME);
});

afterEach(() => vi.restoreAllMocks());

function renderRoutes(path: string, authenticated: boolean) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes authenticated={authenticated} />
      </MemoryRouter>
    </AuthProvider>,
  );
}

describe('the dashboard route is guarded', () => {
  it('sends a signed-out visitor from / to sign-in', () => {
    renderRoutes('/', false);
    expect(screen.getByRole('heading', { name: /sign in/i })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /^dashboard$/i })).not.toBeInTheDocument();
  });

  it('does not fetch the summary for a visitor who never got in', () => {
    // A guard that rendered sign-in while still mounting the page underneath would fire
    // an authenticated request from an anonymous visit and collect a 401 for it.
    renderRoutes('/', false);
    expect(mockedDashboard.fetchDashboardSummary).not.toHaveBeenCalled();
  });

  it('lets an authenticated user reach the dashboard directly', async () => {
    renderRoutes('/', true);
    expect(await screen.findByRole('heading', { name: /^dashboard$/i })).toBeInTheDocument();
    await waitFor(() => {
      expect(mockedDashboard.fetchDashboardSummary).toHaveBeenCalledTimes(1);
    });
  });

  it('redirects an unknown path to the dashboard, which then guards itself', () => {
    // The catch-all sends everything to `/`. For a signed-out visitor that must still
    // land on sign-in rather than a half-rendered dashboard.
    renderRoutes('/no-such-page', false);
    expect(screen.getByRole('heading', { name: /sign in/i })).toBeInTheDocument();
  });
});

describe('US3 scenario 5 — the round trip', () => {
  it('returns the user to the dashboard after signing in', async () => {
    mockedApi.login.mockResolvedValue({ access_token: 'token', expires_in: 900 });

    const user = userEvent.setup();
    render(<App />);

    // Cold load at `/`: the restore settles unauthenticated and the guard intercepts.
    expect(await screen.findByRole('heading', { name: /sign in/i })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/email/i), 'owner@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'Recon!Engine7');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    await waitFor(() => {
      expect(mockedApi.login).toHaveBeenCalledTimes(1);
    });

    // The assertion that matters: back at the dashboard, not dropped somewhere generic.
    expect(await screen.findByRole('heading', { name: /^dashboard$/i })).toBeInTheDocument();
    await waitFor(() => {
      expect(mockedDashboard.fetchDashboardSummary).toHaveBeenCalled();
    });
  });
});
