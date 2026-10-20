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
 *
 * Spec 004 T079 made the scans panel live, so only Findings is held to that rule now. The
 * scans panel has rules of its own below: Blocked and Failed apart, and no row of zeros
 * standing in for "nothing has been scanned".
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

const NO_SCANS = {
  state: 'available' as const,
  active_count: 0,
  recent: [],
  blocked_count_30d: 0,
  failed_count_30d: 0,
};

function scan(overrides: Record<string, unknown> = {}) {
  return {
    id: '44444444-4444-4444-4444-444444444444',
    project_id: '11111111-1111-1111-1111-111111111111',
    target_id: '55555555-5555-5555-5555-555555555555',
    target_value: 'acme-fixture.com',
    state: 'running' as const,
    reason: null,
    basis: { form: 'ownership' as const, grant_id: null },
    created_by: { id: '66666666-6666-6666-6666-666666666666', display_name: 'Ada' },
    attempt_count: 1,
    correlation_id: '77777777-7777-7777-7777-777777777777',
    created_at: '2026-07-30T12:00:00Z',
    ...overrides,
  };
}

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
    scans: NO_SCANS,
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
  it.each(['Findings'])('renders no digit anywhere inside the %s panel', async (label) => {
    renderPage();
    await screen.findByRole('heading', { name: new RegExp(`^${label}$`, 'i') });

    const panel = document.querySelector(`[data-unavailable-panel="${label}"]`);
    expect(panel).not.toBeNull();

    const text = panel?.textContent ?? '';
    expect(text).not.toMatch(/\d/);
    expect(text.length).toBeGreaterThan(0);
  });

  it.each(['Findings'])('says the %s capability is not available yet', async (label) => {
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
    await screen.findByRole('heading', { name: /^findings$/i });

    expect(screen.queryByText(/spec-006/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/spec 5/i)).not.toBeInTheDocument();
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

    const findings = document.querySelector('[data-unavailable-panel="Findings"]');
    expect(findings?.textContent).toMatch(/not available yet/i);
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

  it('does not render security activity, which moved to Account', async () => {
    // "Your recent activity" moved to `settings/Settings.tsx` on 2026-08-05. This asserts
    // only the half that is this page's business — that it is gone from here. That it
    // *arrived* is asserted in `settings.test.tsx`, so a move that dropped the section on
    // the floor cannot pass both files.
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

    const panel = document.querySelector('[data-unavailable-panel="Findings"]');
    expect(panel?.textContent ?? '').not.toMatch(/\d/);
  });
});

describe('scans panel (Spec 004 FR-031, US5 AS5)', () => {
  it('replaces the unavailable placeholder', async () => {
    renderPage();
    await screen.findByRole('heading', { name: /^scans$/i });
    expect(document.querySelector('[data-unavailable-panel="Scans"]')).toBeNull();
  });

  it('says plainly when the organization has no scans, without a row of zeros', async () => {
    renderPage();
    const empty = await screen.findByTestId('scans-empty');
    expect(empty).toHaveTextContent(/no scans yet/i);
    expect(empty.textContent).not.toMatch(/\d/);
    expect(within(empty).getByRole('link', { name: /projects/i })).toHaveAttribute(
      'href',
      '/projects',
    );
  });

  it('shows the active count, and Blocked and Failed as two separate figures', async () => {
    mocked.fetchDashboardSummary.mockResolvedValue(
      summary({
        scans: {
          ...NO_SCANS,
          active_count: 2,
          blocked_count_30d: 3,
          failed_count_30d: 1,
          recent: [scan()],
        },
      }),
    );
    renderPage();
    expect(await screen.findByTestId('scans-active')).toHaveTextContent('2');
    expect(screen.getByTestId('scans-blocked')).toHaveTextContent('3');
    expect(screen.getByTestId('scans-failed')).toHaveTextContent('1');
    expect(screen.getByText('Blocked, last 30 days')).toBeInTheDocument();
    expect(screen.getByText('Failed, last 30 days')).toBeInTheDocument();
  });

  it('lists the recent scans with their state, each linking to its page', async () => {
    mocked.fetchDashboardSummary.mockResolvedValue(
      summary({
        scans: {
          ...NO_SCANS,
          blocked_count_30d: 1,
          recent: [
            scan({ state: 'blocked', reason: 'denied_by_denylist', target_value: 'b.example' }),
            scan({ id: '88888888-8888-8888-8888-888888888888', state: 'succeeded' }),
          ],
        },
      }),
    );
    renderPage();
    const link = await screen.findByRole('link', { name: 'b.example' });
    expect(link).toHaveAttribute('href', '/scans?id=44444444-4444-4444-4444-444444444444');
    const panel = link.closest('section') as HTMLElement;
    expect(within(panel).getByText('Blocked')).toBeInTheDocument();
    expect(within(panel).getByText('Succeeded')).toBeInTheDocument();
  });

  it('counts a scan that is only active, with nothing recent ended, as not empty', async () => {
    mocked.fetchDashboardSummary.mockResolvedValue(
      summary({ scans: { ...NO_SCANS, active_count: 1, recent: [scan()] } }),
    );
    renderPage();
    expect(await screen.findByTestId('scans-active')).toHaveTextContent('1');
    expect(screen.queryByTestId('scans-empty')).not.toBeInTheDocument();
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
