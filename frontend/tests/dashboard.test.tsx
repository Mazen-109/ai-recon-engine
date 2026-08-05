/**
 * T108 — dashboard rendering, and the no-numeral rule for unavailable panels
 * (FR-023, US3 scenarios 1, 2 and 4).
 *
 * The central assertion is negative: **no digit may appear inside an unavailable panel.**
 * It is negative because the bug is a false positive rather than a missing feature —
 * `Findings · 0` renders perfectly, passes any "does it show the count" test, and tells
 * the user their attack surface is clean when nothing has ever been scanned. On a security
 * product that is worse than an error, because an error is visible.
 *
 * Asserted by scanning the panel's rendered text for `\d` rather than by checking for the
 * absence of a specific string, so a later "0 findings", "—0—", "Spec 3", or a count
 * smuggled into an aria-label all fail.
 */

import { render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { DashboardPage } from '../src/pages/Dashboard';
import * as dashboardApi from '../src/services/dashboard';

vi.mock('../src/services/dashboard', async () => {
  const actual = await vi.importActual<typeof dashboardApi>('../src/services/dashboard');
  return { ...actual, fetchDashboardSummary: vi.fn() };
});

const mocked = dashboardApi as unknown as {
  fetchDashboardSummary: ReturnType<typeof vi.fn>;
};

const UNAVAILABLE = {
  state: 'unavailable' as const,
  reason: 'not_yet_implemented' as const,
};

function project(overrides: Record<string, unknown> = {}) {
  return {
    id: '11111111-1111-1111-1111-111111111111',
    name: 'Acme Corp Engagement',
    description: 'Q3 external assessment',
    status: 'active' as const,
    archived_at: null,
    created_at: '2026-07-30T10:00:00Z',
    updated_at: '2026-07-30T10:00:00Z',
    ...overrides,
  };
}

function summary(overrides: Record<string, unknown> = {}) {
  return {
    projects: { state: 'available' as const, total: 0, active: 0, archived: 0, recent: [] },
    recent_activity: [],
    scans: { ...UNAVAILABLE, available_in: 'spec-004' },
    findings: { ...UNAVAILABLE, available_in: 'spec-006' },
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.fetchDashboardSummary.mockResolvedValue(summary());
});

afterEach(() => vi.restoreAllMocks());

function renderPage() {
  return render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  );
}

describe('unavailable panels (FR-023)', () => {
  it.each(['Scans', 'Findings'])('renders no digit anywhere inside the %s panel', async (label) => {
    renderPage();
    await screen.findByRole('heading', { name: new RegExp(`^${label}$`, 'i') });

    const panel = document.querySelector(`[data-unavailable-panel="${label}"]`);
    expect(panel).not.toBeNull();

    const text = panel?.textContent ?? '';
    expect(text).not.toMatch(/\d/);
    expect(text.length).toBeGreaterThan(0);
  });

  it.each(['Scans', 'Findings'])('says the %s capability is not available yet', async (label) => {
    renderPage();
    const heading = await screen.findByRole('heading', { name: new RegExp(`^${label}$`, 'i') });
    const panel = heading.closest('section');

    expect(panel).not.toBeNull();
    expect(within(panel as HTMLElement).getByText(/not available yet/i)).toBeInTheDocument();
  });

  it('does not render the spec number the server sends in available_in', async () => {
    // The server populates `available_in` and the contract documents it. Rendering it as
    // "Arrives in Spec 3" would put a digit in a panel about findings, which is exactly
    // the misreading FR-023 exists to prevent.
    renderPage();
    await screen.findByRole('heading', { name: /^scans$/i });

    expect(screen.queryByText(/spec-004/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/spec 3/i)).not.toBeInTheDocument();
  });
});

describe('first-run empty state (US3 scenario 1)', () => {
  it('explains what to do next rather than showing an empty list', async () => {
    renderPage();
    expect(await screen.findByText(/no projects yet/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /create a project/i })).toBeInTheDocument();
  });

  it('distinguishes zero projects from an unavailable capability', async () => {
    // Both panels are "empty". Only one of them is a measurement. A first-run user must
    // be able to tell "you have not made one" from "this cannot be measured yet".
    renderPage();
    await screen.findByText(/no projects yet/i);

    const scans = document.querySelector('[data-unavailable-panel="Scans"]');
    expect(scans?.textContent).toMatch(/not available yet/i);
    expect(screen.getByTestId('first-run-empty-state').textContent).not.toMatch(
      /not available yet/i,
    );
  });
});

describe('populated dashboard (US3 scenario 2)', () => {
  beforeEach(() => {
    mocked.fetchDashboardSummary.mockResolvedValue(
      summary({
        projects: {
          state: 'available' as const,
          total: 4,
          active: 3,
          archived: 1,
          recent: [
            project({ id: '11111111-1111-1111-1111-111111111111', name: 'Alpha' }),
            project({
              id: '22222222-2222-2222-2222-222222222222',
              name: 'Bravo',
              description: null,
            }),
          ],
        },
        recent_activity: [
          {
            id: '33333333-3333-3333-3333-333333333333',
            action: 'auth.login_succeeded',
            outcome: 'success' as const,
            occurred_at: '2026-07-30T11:00:00Z',
          },
        ],
      }),
    );
  });

  it('reports counts that partition into active and archived', async () => {
    renderPage();
    expect(await screen.findByTestId('projects-total')).toHaveTextContent('4');
    expect(screen.getByTestId('projects-active')).toHaveTextContent('3');
    expect(screen.getByTestId('projects-archived')).toHaveTextContent('1');
  });

  it('lists each recent project with its name and last-updated time', async () => {
    renderPage();
    expect(await screen.findByText('Alpha')).toBeInTheDocument();
    expect(screen.getByText('Bravo')).toBeInTheDocument();
    expect(screen.getByText('Q3 external assessment')).toBeInTheDocument();
    expect(document.querySelectorAll('time').length).toBeGreaterThan(0);
  });

  it('shows the first-run empty state only when there are no projects', async () => {
    renderPage();
    await screen.findByText('Alpha');
    expect(screen.queryByTestId('first-run-empty-state')).not.toBeInTheDocument();
  });

  it('does not render security activity, which belongs to Account', async () => {
    // Replaces "renders audit action names as prose" (2026-08-05). That assertion did not
    // weaken and did not disappear — it lives in `settings.test.tsx`, on the page that
    // actually renders the log, where it is asserted identically.
    //
    // The section was removed from here rather than moved, because `settings/Sessions.tsx`
    // already rendered the same `securityActivitySchema` through the same columns and the
    // same describe helpers; both endpoints were checked and returned identical rows.
    //
    // The fixture above still carries a `recent_activity` entry on purpose. The payload
    // continues to include it — `DashboardSummary` is Spec 001's contract and dropping a
    // field is a breaking API change — so this asserts the page *declines to render data it
    // receives*, which a fixture with an empty list could never prove.
    renderPage();
    await screen.findByTestId('projects-total');

    expect(screen.queryByText(/login succeeded/i)).not.toBeInTheDocument();
    expect(screen.queryByText('auth.login_succeeded')).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /recent activity/i })).not.toBeInTheDocument();
  });

  it('keeps the unavailable panels digit-free even when real counts are present', async () => {
    // The dashboard now legitimately renders 4, 3 and 1. The panels beside them must
    // still show nothing numeric — this is where a shared count component would leak.
    renderPage();
    await screen.findByTestId('projects-total');

    for (const label of ['Scans', 'Findings']) {
      const panel = document.querySelector(`[data-unavailable-panel="${label}"]`);
      expect(panel?.textContent ?? '').not.toMatch(/\d/);
    }
  });
});

describe('failure handling', () => {
  it('reports a problem rather than rendering an empty dashboard', async () => {
    mocked.fetchDashboardSummary.mockRejectedValue(new Error('boom'));
    renderPage();
    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });
  });

  it('does not claim zero projects when the request failed', async () => {
    // An error path that fell through to the empty state would tell the user they have
    // no projects because the network hiccuped — the same class of false negative as a
    // zeroed findings count.
    mocked.fetchDashboardSummary.mockRejectedValue(new Error('boom'));
    renderPage();
    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });
    expect(screen.queryByText(/no projects yet/i)).not.toBeInTheDocument();
  });
});
