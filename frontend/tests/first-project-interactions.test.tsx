/**
 * T169 — SC-002: a first project in under 30 seconds and fewer than four interactions.
 *
 * The paired half of `backend/tests/integration/test_onboarding_timings.py`. SC-002 was
 * the other success criterion with no verifying task; both had been carried as a prose
 * warning inside Phase 3R since the second analysis pass.
 *
 * The interaction count is the falsifiable half of this criterion and the half that
 * regresses silently. Thirty seconds is not at risk from render performance — it is at
 * risk from someone adding a required field, a confirmation step, or a "New project"
 * button that hides the form behind an extra click. Each of those is individually
 * reasonable and none of them announces that it spent part of a stated budget.
 *
 * "Interaction" is counted the way a user would: one filled field or one activated
 * control. Typing a name is one interaction regardless of its length.
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ProjectsPage } from '../src/pages/projects/Projects';
import * as projectsApi from '../src/services/projects';

vi.mock('../src/services/projects', async () => {
  const actual = await vi.importActual<typeof projectsApi>('../src/services/projects');
  return { ...actual, listProjects: vi.fn(), createProject: vi.fn() };
});

const mocked = projectsApi as unknown as {
  listProjects: ReturnType<typeof vi.fn>;
  createProject: ReturnType<typeof vi.fn>;
};

/** SC-002's stated ceiling: strictly fewer than four. */
const SC002_MAX_INTERACTIONS = 4;

beforeEach(() => {
  vi.clearAllMocks();
  mocked.listProjects.mockResolvedValue({ items: [], next_cursor: null });
  mocked.createProject.mockResolvedValue({
    id: '11111111-1111-1111-1111-111111111111',
    name: 'First Engagement',
    description: null,
    status: 'active',
    archived_at: null,
    created_at: '2026-07-30T10:00:00Z',
    updated_at: '2026-07-30T10:00:00Z',
  });
});

afterEach(() => vi.restoreAllMocks());

function renderPage() {
  return render(
    <MemoryRouter>
      <ProjectsPage />
    </MemoryRouter>,
  );
}

describe('SC-002 — first project', () => {
  it('needs fewer than four interactions from an empty workspace', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText(/no projects yet/i);

    let interactions = 0;

    // 1. name the project
    await user.type(screen.getByLabelText(/^name$/i), 'First Engagement');
    interactions += 1;

    // 2. submit
    await user.click(screen.getByRole('button', { name: /create project/i }));
    interactions += 1;

    await waitFor(() => {
      expect(mocked.createProject).toHaveBeenCalledTimes(1);
    });

    expect(interactions).toBeLessThan(SC002_MAX_INTERACTIONS);
  });

  it('reaches the form with no interaction at all', async () => {
    // A "New project" button gating the form would be a third interaction and the
    // most likely way this criterion is spent without anyone noticing.
    renderPage();
    await screen.findByText(/no projects yet/i);

    expect(screen.getByLabelText(/^name$/i)).toBeVisible();
    expect(screen.getByRole('button', { name: /create project/i })).toBeInTheDocument();
  });

  it('does not require a description', async () => {
    // FR-016 makes the description optional. A required second field would push the
    // minimum to three interactions — still passing, but with no margin left.
    const user = userEvent.setup();
    renderPage();
    await screen.findByText(/no projects yet/i);

    await user.type(screen.getByLabelText(/^name$/i), 'First Engagement');
    expect(screen.getByRole('button', { name: /create project/i })).toBeEnabled();

    await user.click(screen.getByRole('button', { name: /create project/i }));
    await waitFor(() => {
      expect(mocked.createProject).toHaveBeenCalledTimes(1);
    });

    const [payload] = mocked.createProject.mock.calls[0] as [{ description?: string | null }];
    expect(payload.description ?? '').toBe('');
  });
});
