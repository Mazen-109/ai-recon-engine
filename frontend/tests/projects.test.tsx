/**
 * T098 — project flow tests against a mocked API.
 *
 * Focused on the behaviours specific to this product rather than generic form mechanics:
 * the 64-character counter, the typed-name delete confirmation, the restore conflict, and
 * the duplicate-name message. Each is a place where a plausible simplification would make
 * the UI misreport what the server did.
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ConfirmDelete } from '../src/components/ConfirmDelete';
import { ProjectsPage } from '../src/pages/projects/Projects';
import * as projectsApi from '../src/services/projects';
import * as targetsApi from '../src/services/targets';

vi.mock('../src/services/projects', async () => {
  const actual = await vi.importActual<typeof projectsApi>('../src/services/projects');
  return {
    ...actual,
    listProjects: vi.fn(),
    createProject: vi.fn(),
    updateProject: vi.fn(),
    archiveProject: vi.fn(),
    restoreProject: vi.fn(),
    deleteProject: vi.fn(),
  };
});

// Mocked from T057, when the projects page grew a real target list. Before that the page
// held only rows it had just created, so an unmocked targets service failed harmlessly into
// the "statement could not be loaded" notice; now an unmocked one would put every test in
// this file through the list's error path.
vi.mock('../src/services/targets', async () => {
  const actual = await vi.importActual<typeof targetsApi>('../src/services/targets');
  return {
    ...actual,
    listTargets: vi.fn(),
    fetchTarget: vi.fn(),
    fetchAttestationStatement: vi.fn(),
  };
});

const targets = targetsApi as unknown as {
  listTargets: ReturnType<typeof vi.fn>;
  fetchTarget: ReturnType<typeof vi.fn>;
  fetchAttestationStatement: ReturnType<typeof vi.fn>;
};

const mocked = projectsApi as unknown as {
  listProjects: ReturnType<typeof vi.fn>;
  createProject: ReturnType<typeof vi.fn>;
  updateProject: ReturnType<typeof vi.fn>;
  archiveProject: ReturnType<typeof vi.fn>;
  restoreProject: ReturnType<typeof vi.fn>;
  deleteProject: ReturnType<typeof vi.fn>;
};

function project(overrides: Partial<projectsApi.Project> = {}): projectsApi.Project {
  return {
    id: '11111111-1111-1111-1111-111111111111',
    name: 'Acme Corp Engagement',
    description: 'Q3 external assessment',
    status: 'active',
    archived_at: null,
    created_at: '2026-07-30T10:00:00Z',
    updated_at: '2026-07-30T10:00:00Z',
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.listProjects.mockResolvedValue({ items: [], next_cursor: null });
  targets.listTargets.mockResolvedValue({ items: [], next_cursor: null });
  targets.fetchAttestationStatement.mockResolvedValue({
    text: 'I am authorized to test this target.',
    version: '2026-08-01',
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

describe('empty state', () => {
  it('invites the user to create their first project', async () => {
    renderPage();
    expect(await screen.findByText(/no projects yet/i)).toBeInTheDocument();
  });
});

describe('name length', () => {
  it('counts against the 64-character limit', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText(/no projects yet/i);

    await user.type(screen.getByLabelText(/^name$/i), 'Acme');
    expect(screen.getByText(/4 \/ 64/)).toBeInTheDocument();
  });

  /*
   * The three boundary-length cases below paste rather than type.
   *
   * `user.type` sends one keystroke at a time, so a 64- or 65-character name was 64 or 65
   * sequential renders inside vitest's default 5s budget. That passed under a bare
   * `vitest run` and timed out under `test:coverage`, where v8 instrumentation makes every
   * render slower — a test that fails only in the gate that CI actually runs.
   *
   * Pasting is still a real user action through the same `change` handler, and what these
   * three assert is a property of the resulting *value*, never of the act of typing. The
   * per-character behaviour that does depend on typing — the live `4 / 64` counter — keeps
   * its `user.type` above.
   *
   * Each one now asserts the field holds what was pasted before asserting the button state.
   * Without that, a paste that silently did nothing would leave an empty field, and two of
   * these three expect a *disabled* button — which an empty field also produces. The speed
   * fix would have bought a test that passes for the wrong reason.
   */
  it('disables submit past the limit', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText(/no projects yet/i);

    const field = screen.getByLabelText(/^name$/i);
    await user.click(field);
    await user.paste('a'.repeat(65));

    expect(field).toHaveValue('a'.repeat(65));
    expect(screen.getByRole('button', { name: /create project/i })).toBeDisabled();
    expect(screen.getByText(/too long/i)).toBeInTheDocument();
  });

  it('accepts exactly 64 characters', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText(/no projects yet/i);

    const field = screen.getByLabelText(/^name$/i);
    await user.click(field);
    await user.paste('a'.repeat(64));

    expect(field).toHaveValue('a'.repeat(64));
    expect(screen.getByRole('button', { name: /create project/i })).toBeEnabled();
  });
});

describe('creating', () => {
  it('sends the trimmed name', async () => {
    const user = userEvent.setup();
    mocked.createProject.mockResolvedValue(project());
    renderPage();
    await screen.findByText(/no projects yet/i);

    await user.type(screen.getByLabelText(/^name$/i), '  Acme Corp  ');
    await user.click(screen.getByRole('button', { name: /create project/i }));

    await waitFor(() =>
      { expect(mocked.createProject).toHaveBeenCalledWith({
        name: 'Acme Corp',
        description: null,
      }); },
    );
  });

  it('explains a duplicate name rather than showing a raw conflict', async () => {
    const user = userEvent.setup();
    mocked.createProject.mockRejectedValue({ error_code: 'conflict', detail: 'Conflict' });
    renderPage();
    await screen.findByText(/no projects yet/i);

    await user.type(screen.getByLabelText(/^name$/i), 'Duplicate');
    await user.click(screen.getByRole('button', { name: /create project/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/already have a project/i);
  });
});

describe('archive and restore', () => {
  it('offers Restore for an archived project', async () => {
    mocked.listProjects.mockResolvedValue({
      items: [project({ status: 'archived', archived_at: '2026-07-30T11:00:00Z' })],
      next_cursor: null,
    });
    renderPage();
    expect(await screen.findByRole('button', { name: /restore/i })).toBeInTheDocument();
  });

  it('explains a restore conflict in the user’s terms', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({
      items: [project({ status: 'archived', archived_at: '2026-07-30T11:00:00Z' })],
      next_cursor: null,
    });
    mocked.restoreProject.mockRejectedValue({ error_code: 'conflict', detail: 'Conflict' });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /restore/i }));

    // The user needs to know the resolution, not just that it failed.
    expect(await screen.findByRole('alert')).toHaveTextContent(/rename it, then restore/i);
  });
});

describe('delete confirmation', () => {
  it('keeps the destructive button unreachable until the name matches', async () => {
    const user = userEvent.setup();
    render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );

    const confirm = screen.getByRole('button', { name: /delete permanently/i });
    expect(confirm).toBeDisabled();

    await user.type(screen.getByLabelText(/type/i), 'Acme Cor');
    expect(confirm).toBeDisabled();

    await user.type(screen.getByLabelText(/type/i), 'p');
    expect(confirm).toBeEnabled();
  });

  it('rejects a case-mismatched name', async () => {
    const user = userEvent.setup();
    render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    await user.type(screen.getByLabelText(/type/i), 'acme corp');
    expect(screen.getByRole('button', { name: /delete permanently/i })).toBeDisabled();
  });

  it('tolerates surrounding whitespace, matching the server', async () => {
    const user = userEvent.setup();
    render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    await user.type(screen.getByLabelText(/type/i), '  Acme Corp  ');
    expect(screen.getByRole('button', { name: /delete permanently/i })).toBeEnabled();
  });

  /**
   * Both of these were found by opening the dialog in a browser on 2026-08-06. It declared
   * `aria-modal="true"` and then left `document.activeElement` on `<body>`: the field that
   * is the entire safety mechanism never received focus, and because the dialog renders in
   * normal flow *below* the table, a user on a long list could press Delete and see nothing
   * appear to happen.
   */
  it('moves focus to the confirmation field when it opens', () => {
    render(<ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />);

    expect(screen.getByLabelText(/type/i)).toHaveFocus();
  });

  it('cancels on Escape rather than trapping the user in the dialog', async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={onConfirm} onCancel={onCancel} />,
    );

    await user.keyboard('{Escape}');

    expect(onCancel).toHaveBeenCalledTimes(1);
    // Escape is the *safe* direction. A handler wired to the wrong callback would delete a
    // project on a keypress people use to mean "get me out of here".
    expect(onConfirm).not.toHaveBeenCalled();
  });

  /**
   * The product owner's 2026-08-06 ruling: make it a true modal rather than drop the
   * `aria-modal` claim. These four assertions are what "true" has to mean — the claim is
   * only honest if the keyboard cannot leave, the page behind cannot move, and focus goes
   * back where it came from.
   */
  it('traps Tab inside the dialog, so aria-modal is true for the keyboard too', async () => {
    const user = userEvent.setup();
    render(
      <>
        <button type="button">outside before</button>
        <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />
        <button type="button">outside after</button>
      </>,
    );

    const field = screen.getByLabelText(/type/i);
    const cancel = screen.getByRole('button', { name: /^cancel$/i });
    expect(field).toHaveFocus();

    // Forward from the last stop wraps to the first, rather than escaping to the page.
    await user.tab();
    expect(cancel).toHaveFocus();
    await user.tab();
    expect(field).toHaveFocus();

    // And backwards.
    await user.tab({ shift: true });
    expect(cancel).toHaveFocus();

    expect(screen.getByRole('button', { name: /outside after/i })).not.toHaveFocus();
    expect(screen.getByRole('button', { name: /outside before/i })).not.toHaveFocus();
  });

  it('keeps the hard delete out of the tab cycle until the name matches', async () => {
    const user = userEvent.setup();
    render(<ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />);

    // Two stops while disabled: the field and Cancel. The trap reads the focusable set on
    // every Tab precisely so the destructive button joins it only once it is enabled.
    await user.tab();
    expect(screen.getByRole('button', { name: /^cancel$/i })).toHaveFocus();
    await user.tab();
    expect(screen.getByLabelText(/type/i)).toHaveFocus();

    await user.type(screen.getByLabelText(/type/i), 'Acme Corp');
    await user.tab();
    expect(screen.getByRole('button', { name: /^cancel$/i })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole('button', { name: /delete permanently/i })).toHaveFocus();
  });

  it('pulls focus back in if it lands outside while the modal is up', async () => {
    const user = userEvent.setup();
    render(
      <>
        <button type="button">outside</button>
        <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />
      </>,
    );

    // Focus can leave without a Tab — a click on the page behind, or anything that calls
    // focus() directly. The trap has to recover on the next keystroke rather than assume
    // it was never left, otherwise one stray click reopens the whole page to the keyboard.
    screen.getByRole('button', { name: /outside/i }).focus();
    await user.tab();

    expect(screen.getByLabelText(/type/i)).toHaveFocus();
  });

  it('locks the page behind it and releases on close', () => {
    const { unmount } = render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    expect(document.body).toHaveStyle({ overflow: 'hidden' });

    unmount();
    expect(document.body).not.toHaveStyle({ overflow: 'hidden' });
  });

  it('returns focus to the control that opened it', () => {
    render(<button type="button">Delete</button>);
    const opener = screen.getByRole('button', { name: /delete/i });
    opener.focus();

    const { unmount } = render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    expect(screen.getByLabelText(/type/i)).toHaveFocus();

    unmount();
    expect(opener).toHaveFocus();
  });

  it('ignores Escape while the delete is in flight', async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" busy onConfirm={vi.fn()} onCancel={onCancel} />,
    );

    await user.keyboard('{Escape}');

    expect(onCancel).not.toHaveBeenCalled();
  });

  it('points the user at archiving as the non-destructive option', () => {
    render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    expect(screen.getByText(/archive/i)).toBeInTheDocument();
    expect(screen.getByText(/cannot be undone/i)).toBeInTheDocument();
  });

  it('passes the typed name to the caller', async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    render(
      <ConfirmDelete subject="Acme Corp" noun="project" reversibleAlternative="archive" onConfirm={onConfirm} onCancel={vi.fn()} />,
    );
    await user.type(screen.getByLabelText(/type/i), 'Acme Corp');
    await user.click(screen.getByRole('button', { name: /delete permanently/i }));
    expect(onConfirm).toHaveBeenCalledWith('Acme Corp');
  });
});

describe('renaming', () => {
  it('opens a rename form prefilled with the current name', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /rename/i }));
    expect(screen.getByLabelText(/new name/i)).toHaveValue('Acme Corp Engagement');
  });

  it('sends the trimmed new name', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    mocked.updateProject.mockResolvedValue(project({ name: 'Renamed' }));
    renderPage();

    await user.click(await screen.findByRole('button', { name: /rename/i }));
    const field = screen.getByLabelText(/new name/i);
    await user.clear(field);
    await user.type(field, '  Renamed  ');
    await user.click(screen.getByRole('button', { name: /^save$/i }));

    await waitFor(() =>
      { expect(mocked.updateProject).toHaveBeenCalledWith(project().id, { name: 'Renamed' }); },
    );
  });

  it('explains a rename conflict', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    mocked.updateProject.mockRejectedValue({ error_code: 'conflict', detail: 'Conflict' });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /rename/i }));
    await user.click(screen.getByRole('button', { name: /^save$/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/already uses that name/i);
  });

  it('can be cancelled without saving', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /rename/i }));
    await user.click(screen.getByRole('button', { name: /cancel/i }));

    expect(screen.queryByLabelText(/new name/i)).not.toBeInTheDocument();
    expect(mocked.updateProject).not.toHaveBeenCalled();
  });

  it('disables save for an over-long name', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /rename/i }));
    const field = screen.getByLabelText(/new name/i);
    await user.clear(field);
    // Pasted, per the note above the create-form boundary cases. This is the one that
    // actually timed out under coverage, and the one whose disabled-button assertion an
    // empty field would satisfy on its own.
    await user.paste('a'.repeat(65));

    expect(field).toHaveValue('a'.repeat(65));
    expect(screen.getByRole('button', { name: /^save$/i })).toBeDisabled();
  });
});

describe('archiving', () => {
  it('archives an active project', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    mocked.archiveProject.mockResolvedValue(project({ status: 'archived' }));
    renderPage();

    await user.click(await screen.findByRole('button', { name: /archive/i }));
    await waitFor(() => { expect(mocked.archiveProject).toHaveBeenCalledWith(project().id); });
  });

  it('surfaces an unexpected archive failure', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    mocked.archiveProject.mockRejectedValue({ detail: 'Service unavailable.' });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /archive/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/service unavailable/i);
  });
});

describe('status filter', () => {
  it('requests archived projects when the filter changes', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText(/no projects yet/i);

    await user.click(screen.getByRole('radio', { name: 'archived' }));
    await waitFor(() =>
      { expect(mocked.listProjects).toHaveBeenCalledWith({ status: 'archived' }); },
    );
  });

  it('uses a filter-specific empty message', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText(/no projects yet/i);

    await user.click(screen.getByRole('radio', { name: 'archived' }));
    expect(await screen.findByText(/no archived projects/i)).toBeInTheDocument();
  });
});

describe('list failures', () => {
  it('reports a failed load instead of showing an empty list', async () => {
    mocked.listProjects.mockRejectedValue({ detail: 'Could not load projects.' });
    renderPage();
    // An empty list would read as "you have no projects", which is a different claim.
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not load/i);
  });
});

describe('deleting from the list', () => {
  it('completes the delete with the typed name', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    mocked.deleteProject.mockResolvedValue(undefined);
    renderPage();

    await user.click(await screen.findByRole('button', { name: /^delete$/i }));
    await user.type(screen.getByLabelText(/type/i), 'Acme Corp Engagement');
    await user.click(screen.getByRole('button', { name: /delete permanently/i }));

    await waitFor(() =>
      { expect(mocked.deleteProject).toHaveBeenCalledWith(project().id, 'Acme Corp Engagement'); },
    );
  });

  it('surfaces a server-side confirmation mismatch', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    mocked.deleteProject.mockRejectedValue({ detail: 'The name you typed does not match.' });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /^delete$/i }));
    await user.type(screen.getByLabelText(/type/i), 'Acme Corp Engagement');
    await user.click(screen.getByRole('button', { name: /delete permanently/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/does not match/i);
  });

  it('can be dismissed without deleting', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /^delete$/i }));
    await user.click(screen.getByRole('button', { name: /cancel/i }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(mocked.deleteProject).not.toHaveBeenCalled();
  });
});

/**
 * T042 — the target list on the project page.
 *
 * There is no list endpoint yet (US2 builds it), so the only targets this screen can know
 * about are the ones it just created. The assertions below are as much about what the
 * screen must *not* claim: an empty state reading "no targets" would be a statement about
 * the project that this page has no way to check, and the dashboard's `unavailable` panels
 * exist because that shape of lie is the easy one to ship.
 */
describe('adding targets to a project', () => {
  it('opens the add-target form for the project whose row was used', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /add target/i }));

    expect(
      await screen.findByRole('heading', { name: /add a target to acme corp engagement/i }),
    ).toBeInTheDocument();
  });

  it('now says the project has no targets, because it can finally ask', async () => {
    // The inverse of what this test asserted until T057, and the change is the point. With
    // no list endpoint, "no targets" was a claim about the project that the page had no way
    // to check, so it said "only what you added in this session" instead. The endpoint
    // exists now: an empty result *is* an empty project, and FR-019 asks for a state that
    // explains what a target is rather than an empty table.
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    renderPage();

    await user.click(await screen.findByRole('button', { name: /add target/i }));

    expect(await screen.findByText(/no targets yet/i)).toBeInTheDocument();
    expect(screen.getByText(/authorization claim/i)).toBeInTheDocument();
    expect(screen.queryByText(/only what you added in this session/i)).not.toBeInTheDocument();
  });

  it('closes again, and forgets the session list with it', async () => {
    const user = userEvent.setup();
    mocked.listProjects.mockResolvedValue({ items: [project()], next_cursor: null });
    renderPage();
    await user.click(await screen.findByRole('button', { name: /add target/i }));

    await user.click(screen.getByRole('button', { name: /done with targets/i }));

    expect(screen.queryByRole('heading', { name: /add a target/i })).not.toBeInTheDocument();
  });
});
