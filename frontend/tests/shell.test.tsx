/**
 * Application shell and routing (US1, US3 scenario 5).
 *
 * `App.tsx` and `routes.tsx` were both at **0% coverage** — never rendered by any test,
 * which the constitution's 80% frontend gate caught. They carry two behaviours that matter:
 *
 * * the cold-load restore, because the access token lives in memory only, so every page
 *   reload starts unauthenticated and must silently exchange the refresh cookie;
 * * the route guard, which sends an anonymous visitor to sign-in and remembers where they
 *   were headed (US3 scenario 5).
 *
 * The guard is a usability control, not a security one — the server authorizes every
 * request regardless — so these assert redirect behaviour, not protection.
 *
 * Spec 005 T051, written before the shell carried it: while a delayed recovery is pending,
 * every signed-in screen says when it takes effect and offers Cancel, which needs no
 * password (FR-035, FR-036); and a sign-in with a recovery code lands on a screen that
 * says how many codes remain, with the way to generate more (D10).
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
import * as factorsModule from '../src/services/factors';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    bootstrap: vi.fn(),
    onAuthChange: vi.fn(() => () => undefined),
    getAccessToken: vi.fn(() => null),
  };
});

// T174 — the dashboard is now a real page behind `/`, so rendering the router
// authenticated would otherwise reach the network.
vi.mock('../src/services/dashboard', async () => {
  const actual = await vi.importActual<typeof dashboardModule>('../src/services/dashboard');
  return { ...actual, fetchDashboardSummary: vi.fn() };
});

// T023 — and now `WorkspaceShell` wraps every protected route and reads `/me` for the
// tenant readout, which is the same situation one component further out.
vi.mock('../src/services/account', async () => {
  const actual = await vi.importActual<typeof accountModule>('../src/services/account');
  return { ...actual, fetchCurrentUser: vi.fn() };
});

// Spec 005 T051 — the shell reads the second-factor overview for a pending recovery.
vi.mock('../src/services/factors', async () => {
  const actual = await vi.importActual<typeof factorsModule>('../src/services/factors');
  return { ...actual, getOverview: vi.fn(), cancelMyRecovery: vi.fn() };
});

const mockedFactors = factorsModule as unknown as {
  getOverview: ReturnType<typeof vi.fn>;
  cancelMyRecovery: ReturnType<typeof vi.fn>;
};

const NO_RECOVERY = { factors: [], recovery_codes_remaining: 0, recovery: null, enrollable: [] };

const mockedDashboard = dashboardModule as unknown as {
  fetchDashboardSummary: ReturnType<typeof vi.fn>;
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

const mocked = apiModule as unknown as {
  bootstrap: ReturnType<typeof vi.fn>;
  onAuthChange: ReturnType<typeof vi.fn>;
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

beforeEach(() => {
  vi.clearAllMocks();
  mocked.bootstrap.mockResolvedValue(false);
  mocked.onAuthChange.mockReturnValue(() => undefined);
  mockedDashboard.fetchDashboardSummary.mockResolvedValue(EMPTY_SUMMARY);
  mockedAccount.fetchCurrentUser.mockResolvedValue(ME);
  mockedFactors.getOverview.mockResolvedValue(NO_RECOVERY);
});

afterEach(() => vi.restoreAllMocks());

describe('App shell', () => {
  it('attempts to restore a session on mount', async () => {
    render(<App />);
    await waitFor(() => {
      expect(mocked.bootstrap).toHaveBeenCalledTimes(1);
    });
  });

  it('subscribes to auth changes so a revoked session updates the UI', async () => {
    render(<App />);
    await waitFor(() => {
      expect(mocked.onAuthChange).toHaveBeenCalled();
    });
  });

  it('renders something rather than a blank page while restoring', () => {
    // `bootstrap` never settles here, holding the shell in its restoring state.
    mocked.bootstrap.mockReturnValue(new Promise(() => undefined));
    const { container } = render(<App />);
    expect(container.textContent.length).toBeGreaterThan(0);
  });

  it('renders the real router without a missing-provider crash', async () => {
    // The regression this guards: App did not render AuthProvider while SignIn calls
    // useAuth, so the real /sign-in page threw. Mocking useAuth in page tests hid it.
    render(<App />);
    expect(await screen.findByRole('heading', { name: /sign in/i })).toBeInTheDocument();
  });
});

describe('route guard', () => {
  function renderRoutes(path: string, authenticated: boolean) {
    // Wrapped in AuthProvider because that is how the real shell renders them — pages
    // like SignIn read `useAuth`. Rendering the routes bare is what let the missing
    // provider reach production unnoticed.
    return render(
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes authenticated={authenticated} />
        </MemoryRouter>
      </AuthProvider>,
    );
  }

  it('sends an anonymous visitor from the dashboard to sign-in', () => {
    renderRoutes('/', false);
    expect(screen.getByRole('heading', { name: /sign in/i })).toBeInTheDocument();
  });

  it('sends an anonymous visitor from projects to sign-in', () => {
    renderRoutes('/projects', false);
    expect(screen.getByRole('heading', { name: /sign in/i })).toBeInTheDocument();
  });

  it('lets an authenticated user reach projects', () => {
    renderRoutes('/projects', true);
    expect(screen.getByRole('heading', { name: /^projects$/i })).toBeInTheDocument();
  });

  it('serves the real dashboard at / for an authenticated user, not a placeholder', async () => {
    // T174. The regression this guards is subtler than a crash: `/` rendered
    // `<Placeholder title="Dashboard" />`, so a fully built and unit-tested DashboardPage
    // could sit unreachable while every one of its own tests passed. Asserting the
    // heading alone would not catch it — the placeholder had the same heading.
    renderRoutes('/', true);

    expect(await screen.findByRole('heading', { name: /^dashboard$/i })).toBeInTheDocument();
    expect(screen.queryByText(/this view arrives with its user story/i)).not.toBeInTheDocument();
    await waitFor(() => {
      expect(mockedDashboard.fetchDashboardSummary).toHaveBeenCalled();
    });
  });

  it('leaves the public auth routes reachable without a session', () => {
    renderRoutes('/register', false);
    expect(screen.getByRole('heading', { name: /create an account/i })).toBeInTheDocument();
  });

  it('serves the reset-password route anonymously', () => {
    renderRoutes('/reset-password', false);
    expect(screen.getByRole('heading', { name: /reset your password/i })).toBeInTheDocument();
  });

  it('serves the confirm-email route anonymously', () => {
    renderRoutes('/confirm-email', false);
    // Without a token the page asks for an address to resend to.
    expect(screen.getByRole('heading')).toBeInTheDocument();
  });

  it('renders a not-found route rather than a blank page', async () => {
    renderRoutes('/no-such-page', true);
    // The catch-all redirects to `/`, which since T174 is a real page that loads
    // asynchronously — awaiting it is what keeps the settle inside `act`.
    expect(await screen.findByRole('heading', { name: /^dashboard$/i })).toBeInTheDocument();
    expect(document.body.textContent.length).toBeGreaterThan(0);
  });
});

describe('a pending recovery, on every signed-in screen', () => {
  function renderSignedIn(entry: string | { pathname: string; state: unknown } = '/projects') {
    return render(
      <AuthProvider>
        <MemoryRouter initialEntries={[entry]}>
          <AppRoutes authenticated />
        </MemoryRouter>
      </AuthProvider>,
    );
  }

  it('says when it takes effect, and cancels without a password', async () => {
    mockedFactors.getOverview.mockResolvedValue({
      ...NO_RECOVERY,
      recovery: { started_at: '2026-10-25T10:00:00Z', effective_at: '2026-11-01T10:00:00Z' },
    });
    mockedFactors.cancelMyRecovery.mockResolvedValue(undefined);
    renderSignedIn();
    expect(
      await screen.findByText(/A recovery of your account takes effect on/),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel the recovery' }));
    expect(mockedFactors.cancelMyRecovery).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/The recovery was cancelled/)).toBeInTheDocument();
    expect(screen.queryByText(/takes effect on/)).not.toBeInTheDocument();
  });

  it('shows nothing when none is pending', async () => {
    renderSignedIn();
    await waitFor(() => {
      expect(mockedFactors.getOverview).toHaveBeenCalled();
    });
    expect(screen.queryByText(/A recovery of your account/)).not.toBeInTheDocument();
  });

  it('says how many recovery codes remain after signing in with one', async () => {
    renderSignedIn({ pathname: '/projects', state: { recoveryCodesRemaining: 3 } });
    expect(await screen.findByText(/3 recovery codes remain/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Generate new codes' })).toHaveAttribute(
      'href',
      '/settings/security',
    );
  });
});
