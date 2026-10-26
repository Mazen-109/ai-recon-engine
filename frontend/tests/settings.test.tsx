/**
 * T122 — settings flows and revoked-session recovery (US4).
 *
 * Two things here are worth more than the CRUD coverage around them.
 *
 * **The draft mechanism must preserve the profile form and must not touch the password
 * form.** Those are one mechanism with two opposite requirements, and the failure is
 * silent in both directions: a lost draft is an annoyance, a persisted password is a
 * credential in `sessionStorage` that no test would notice unless it looked.
 *
 * **The current session must not offer an "End session" button.** Absent rather than
 * disabled — asserted because "disable it" is the obvious implementation and it produces
 * a control the user cannot use and cannot explain.
 */

import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SessionsPage } from '../src/pages/settings/Sessions';
import { SettingsPage } from '../src/pages/settings/Settings';
import * as accountApi from '../src/services/account';
import * as apiModule from '../src/services/api';
import * as factorsApi from '../src/services/factors';
import { describeAuditAction } from '../src/lib/format';

vi.mock('../src/services/account', async () => {
  const actual = await vi.importActual<typeof accountApi>('../src/services/account');
  return {
    ...actual,
    fetchCurrentUser: vi.fn(),
    updateProfile: vi.fn(),
    changePassword: vi.fn(),
    listSessions: vi.fn(),
    revokeSession: vi.fn(),
    listSecurityActivity: vi.fn(),
  };
});

// `onSessionEnded` is mocked so a test can capture the page's listener and invoke it,
// rather than api.ts growing a test-only emitter. The signal is the contract between the
// two modules; firing it directly is what makes this an integration test of the
// recovery behaviour rather than of `fetch`.
vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    onSessionEnded: vi.fn((listener: () => void) => {
      sessionEndedListeners.add(listener);
      return () => sessionEndedListeners.delete(listener);
    }),
  };
});

const sessionEndedListeners = new Set<() => void>();

function endSession(): void {
  for (const listener of sessionEndedListeners) listener();
}

// Spec 005 T057 — Sessions reads the overview, to mark a password-only session on an
// account that has a second factor (FR-022).
vi.mock('../src/services/factors', async () => {
  const actual = await vi.importActual<typeof factorsApi>('../src/services/factors');
  return { ...actual, getOverview: vi.fn() };
});

const mockedFactors = factorsApi as unknown as { getOverview: ReturnType<typeof vi.fn> };

const NO_FACTOR = { factors: [], recovery_codes_remaining: 0, recovery: null, enrollable: [] };
const WITH_AUTHENTICATOR = {
  ...NO_FACTOR,
  factors: [
    {
      kind: 'totp',
      proved_at: '2026-10-23T10:00:00Z',
      last_used_at: null,
      phone_last_digits: null,
    },
  ],
  recovery_codes_remaining: 10,
};

const mocked = accountApi as unknown as {
  fetchCurrentUser: ReturnType<typeof vi.fn>;
  updateProfile: ReturnType<typeof vi.fn>;
  changePassword: ReturnType<typeof vi.fn>;
  listSessions: ReturnType<typeof vi.fn>;
  revokeSession: ReturnType<typeof vi.fn>;
  listSecurityActivity: ReturnType<typeof vi.fn>;
};

const USER = {
  id: '11111111-1111-1111-1111-111111111111',
  email: 'owner@example.com',
  display_name: 'Ada',
  status: 'active' as const,
  timezone: 'Europe/London',
  last_login_at: '2026-07-30T10:00:00Z',
  created_at: '2026-07-01T10:00:00Z',
  organization: {
    id: '22222222-2222-2222-2222-222222222222',
    name: 'Acme Security',
    slug: 'acme-security',
    role: 'owner' as const,
  },
};

function session(overrides: Record<string, unknown> = {}) {
  return {
    id: '33333333-3333-3333-3333-333333333333',
    is_current: false,
    device_description: 'Firefox on macOS',
    approximate_location: null,
    auth_factors: ['password'],
    issued_at: '2026-07-30T09:00:00Z',
    last_active_at: '2026-07-30T11:00:00Z',
    expires_at: '2026-07-30T11:30:00Z',
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockedFactors.getOverview.mockResolvedValue(NO_FACTOR);
  window.sessionStorage.clear();
  sessionEndedListeners.clear();
  mocked.fetchCurrentUser.mockResolvedValue(USER);
  mocked.updateProfile.mockResolvedValue(USER);
  mocked.changePassword.mockResolvedValue(undefined);
  mocked.listSessions.mockResolvedValue([]);
  mocked.revokeSession.mockResolvedValue(undefined);
  mocked.listSecurityActivity.mockResolvedValue({ items: [], next_cursor: null });
});

afterEach(() => vi.restoreAllMocks());

function renderSettings() {
  return render(
    <MemoryRouter>
      <SettingsPage />
    </MemoryRouter>,
  );
}

function renderSessions() {
  return render(
    <MemoryRouter>
      <SessionsPage />
    </MemoryRouter>,
  );
}

describe('profile (FR-025)', () => {
  it('loads the current values into the form', async () => {
    renderSettings();
    expect(await screen.findByLabelText(/display name/i)).toHaveValue('Ada');
    expect(screen.getByLabelText(/time zone/i)).toHaveValue('Europe/London');
  });

  it('saves a changed display name', async () => {
    const user = userEvent.setup();
    renderSettings();
    const field = await screen.findByLabelText(/display name/i);

    await user.clear(field);
    await user.type(field, 'Grace');
    await user.click(screen.getByRole('button', { name: /save profile/i }));

    await waitFor(() => {
      expect(mocked.updateProfile).toHaveBeenCalledWith(
        expect.objectContaining({ display_name: 'Grace' }),
      );
    });
  });

  it('sends null rather than an empty string when the name is cleared', async () => {
    // The contract types `display_name` as `[string, 'null']`. An empty string would be
    // stored as an empty display name, which renders as a blank where a name should be.
    const user = userEvent.setup();
    renderSettings();

    await user.clear(await screen.findByLabelText(/display name/i));
    await user.click(screen.getByRole('button', { name: /save profile/i }));

    await waitFor(() => {
      expect(mocked.updateProfile).toHaveBeenCalledWith(
        expect.objectContaining({ display_name: null }),
      );
    });
  });

  it('reports a rejected time zone rather than appearing to succeed', async () => {
    mocked.updateProfile.mockRejectedValue(new Error('invalid timezone'));
    const user = userEvent.setup();
    renderSettings();

    await user.click(await screen.findByRole('button', { name: /save profile/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });
  });
});

describe('reaching the full session log', () => {
  /**
   * Until 2026-08-06 `/settings/sessions` was reachable only by typing the URL: enumerating
   * every anchor on every signed-in screen turned up four destinations — the wordmark,
   * Dashboard, Projects and Account — and none of them was this one. The page holds the
   * paginated history *and* the only control that ends a session someone else is holding,
   * so an orphaned route made session revocation unreachable through the interface.
   *
   * This asserts the link exists and points at the right place, which is the part a future
   * refactor of the panel head could silently drop.
   */
  it('links from the account page to sessions and activity', async () => {
    renderSettings();

    const link = await screen.findByRole('link', { name: /all sessions and activity/i });
    expect(link).toHaveAttribute('href', '/settings/sessions');
  });
});

describe('password change (FR-026)', () => {
  it('warns that other sessions will end before the user submits', async () => {
    renderSettings();
    expect(await screen.findByText(/signs you out everywhere else/i)).toBeInTheDocument();
  });

  /**
   * Chrome logs "Password forms should have (optionally hidden) username fields for
   * accessibility" without this, and it is not merely a console nag: with no username in
   * scope a credential manager cannot tell which account the new password belongs to, so it
   * saves nothing or offers to overwrite an unrelated entry.
   *
   * `type="hidden"` would not do — Chrome does not accept it as a username — which is why
   * this is a text input hidden by attribute, and why `a11y.test.tsx`'s accessible-name
   * sweep skips nodes outside the accessibility tree.
   */
  it('carries a username for credential managers, out of the accessibility tree', async () => {
    const { container } = renderSettings();
    await screen.findByLabelText(/current password/i);

    const username = container.querySelector('input[autocomplete="username"]');
    expect(username).not.toBeNull();
    expect(username).toHaveValue('owner@example.com');
    expect(username).toHaveAttribute('aria-hidden', 'true');
    expect(username).toHaveAttribute('hidden');
  });

  it('submits both passwords', async () => {
    const user = userEvent.setup();
    renderSettings();

    await user.type(await screen.findByLabelText(/current password/i), 'Recon!Engine7');
    await user.type(screen.getByLabelText(/new password/i), 'Different!Pass8');
    await user.click(screen.getByRole('button', { name: /change password/i }));

    await waitFor(() => {
      expect(mocked.changePassword).toHaveBeenCalledWith({
        current_password: 'Recon!Engine7',
        new_password: 'Different!Pass8',
      });
    });
  });

  it('clears the fields after a successful change', async () => {
    const user = userEvent.setup();
    renderSettings();

    await user.type(await screen.findByLabelText(/current password/i), 'Recon!Engine7');
    await user.type(screen.getByLabelText(/new password/i), 'Different!Pass8');
    await user.click(screen.getByRole('button', { name: /change password/i }));

    await waitFor(() => {
      expect(screen.getByLabelText(/current password/i)).toHaveValue('');
    });
    expect(screen.getByLabelText(/new password/i)).toHaveValue('');
  });

  it('keeps the submit button unusable until both fields are filled', async () => {
    const user = userEvent.setup();
    renderSettings();

    const submit = await screen.findByRole('button', { name: /change password/i });
    expect(submit).toBeDisabled();

    await user.type(screen.getByLabelText(/current password/i), 'Recon!Engine7');
    expect(submit).toBeDisabled();

    await user.type(screen.getByLabelText(/new password/i), 'Different!Pass8');
    expect(submit).toBeEnabled();
  });

  it('reports a wrong current password', async () => {
    mocked.changePassword.mockRejectedValue(new Error('incorrect'));
    const user = userEvent.setup();
    renderSettings();

    await user.type(await screen.findByLabelText(/current password/i), 'Wrong!Pass9');
    await user.type(screen.getByLabelText(/new password/i), 'Different!Pass8');
    await user.click(screen.getByRole('button', { name: /change password/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });
  });
});

describe('revoked-session recovery (T121, spec Edge Cases)', () => {
  it('preserves unsaved profile edits when the session ends mid-edit', async () => {
    const user = userEvent.setup();
    const { unmount } = renderSettings();

    const field = await screen.findByLabelText(/display name/i);
    await user.clear(field);
    await user.type(field, 'Half-typed name');

    // A password change in another tab revokes this session; the API client notices on
    // its next request and fires the signal the page is subscribed to.
    endSession();
    unmount();

    // The user signs in again and returns to settings.
    renderSettings();
    await waitFor(() => {
      expect(screen.getByLabelText(/display name/i)).toHaveValue('Half-typed name');
    });
    expect(screen.getByRole('status')).toHaveTextContent(/kept the changes/i);
  });

  it('never writes password fields to storage', async () => {
    // The assertion that matters most in this file. `drafts.ts` cannot enforce this
    // itself — it stores whatever it is handed — so the guarantee lives here.
    const user = userEvent.setup();
    renderSettings();

    await user.type(await screen.findByLabelText(/current password/i), 'Recon!Engine7');
    await user.type(screen.getByLabelText(/new password/i), 'Different!Pass8');

    endSession();

    const dumped = JSON.stringify(window.sessionStorage);
    expect(dumped).not.toContain('Recon!Engine7');
    expect(dumped).not.toContain('Different!Pass8');
  });

  it('restores a draft only once', async () => {
    const user = userEvent.setup();
    const first = renderSettings();

    const field = await screen.findByLabelText(/display name/i);
    await user.clear(field);
    await user.type(field, 'Once only');
    endSession();
    first.unmount();

    const second = renderSettings();
    await waitFor(() => {
      expect(screen.getByLabelText(/display name/i)).toHaveValue('Once only');
    });
    second.unmount();

    // A draft that survived its own restore would resurrect stale edits over the
    // server's newer values on every subsequent visit.
    renderSettings();
    await waitFor(() => {
      expect(screen.getByLabelText(/display name/i)).toHaveValue('Ada');
    });
  });
});

describe('active sessions (FR-027)', () => {
  it('lists each session with its device and last-active time', async () => {
    mocked.listSessions.mockResolvedValue([
      session({ device_description: 'Chrome on Windows' }),
      session({ id: '44444444-4444-4444-4444-444444444444', is_current: true }),
    ]);
    renderSessions();

    expect(await screen.findByText('Chrome on Windows')).toBeInTheDocument();
    expect(document.querySelectorAll('time').length).toBeGreaterThan(0);
  });

  it('offers no end-session control for the current device', async () => {
    mocked.listSessions.mockResolvedValue([
      session({ id: '44444444-4444-4444-4444-444444444444', is_current: true }),
    ]);
    renderSessions();

    await screen.findByText(/this device/i);
    expect(screen.queryByRole('button', { name: /end session/i })).not.toBeInTheDocument();
  });

  it('ends another session and reloads the list', async () => {
    mocked.listSessions.mockResolvedValue([session()]);
    const user = userEvent.setup();
    renderSessions();

    await user.click(await screen.findByRole('button', { name: /end session/i }));

    await waitFor(() => {
      expect(mocked.revokeSession).toHaveBeenCalledWith(session().id);
    });
    // Reloaded from the server rather than filtered locally.
    await waitFor(() => {
      expect(mocked.listSessions).toHaveBeenCalledTimes(2);
    });
  });

  it('names an unknown device rather than leaving the row blank', async () => {
    mocked.listSessions.mockResolvedValue([
      session({ device_description: null, approximate_location: null }),
    ]);
    renderSessions();

    expect(await screen.findByText(/unknown device/i)).toBeInTheDocument();
    expect(screen.getByText(/unknown location/i)).toBeInTheDocument();
  });
});

describe('recent activity on the Account page', () => {
  // Moved here from the Dashboard on 2026-08-05. This is the arrival half of that move;
  // `dashboard.test.tsx` asserts the departure half. Split across the two files on purpose:
  // a "move" that deleted the section instead of relocating it passes the departure test on
  // its own, and only fails when something asserts it landed.
  it('renders the section the Dashboard used to carry', async () => {
    mocked.listSecurityActivity.mockResolvedValue({
      items: [
        {
          id: '55555555-5555-5555-5555-555555555555',
          action: 'auth.login_succeeded',
          outcome: 'success' as const,
          occurred_at: '2026-08-05T11:00:00Z',
        },
      ],
      next_cursor: null,
    });

    renderSettings();

    expect(
      await screen.findByRole('heading', { name: /your recent activity/i }),
    ).toBeInTheDocument();
    // Prose, not machine identifiers — the rule the Dashboard's copy used to guard.
    expect(await screen.findByText(/login succeeded/i)).toBeInTheDocument();
    expect(screen.queryByText('auth.login_succeeded')).not.toBeInTheDocument();
  });

  it('says so plainly when there is nothing to show', async () => {
    renderSettings();
    expect(await screen.findByText(/nothing recorded yet/i)).toBeInTheDocument();
  });

  it('keeps the profile form usable when the activity request fails', async () => {
    // The section is a passenger on this page. A failed audit fetch must not take the
    // reason the user came here down with it.
    mocked.listSecurityActivity.mockRejectedValue(new Error('boom'));

    renderSettings();

    expect(await screen.findByLabelText(/display name/i)).toHaveValue('Ada');
    expect(screen.getByRole('button', { name: /save profile/i })).toBeEnabled();
  });
});

describe('security activity (FR-028)', () => {
  it('renders action names as prose', async () => {
    mocked.listSecurityActivity.mockResolvedValue({
      items: [
        {
          id: '55555555-5555-5555-5555-555555555555',
          action: 'auth.login_succeeded',
          outcome: 'success' as const,
          occurred_at: '2026-07-30T11:00:00Z',
        },
      ],
      next_cursor: null,
    });
    renderSessions();

    expect(await screen.findByText(/login succeeded/i)).toBeInTheDocument();
    expect(screen.queryByText('auth.login_succeeded')).not.toBeInTheDocument();
  });

  it('marks a failed attempt in text, not only by colour', async () => {
    mocked.listSecurityActivity.mockResolvedValue({
      items: [
        {
          id: '66666666-6666-6666-6666-666666666666',
          action: 'auth.password_changed',
          outcome: 'failure' as const,
          occurred_at: '2026-07-30T11:00:00Z',
        },
      ],
      next_cursor: null,
    });
    renderSessions();

    const entry = await screen.findByText(/password changed/i);
    // `tr`, not `li`: T034 moved this collection from a `<ul>` to the `Table` primitive.
    // The assertion is unchanged in what it checks and how strictly — the failure word
    // must be inside the same row as its event, which is the property that stops "Failed"
    // drifting into a legend or a summary line where it says nothing about *which* attempt
    // failed.
    const row = entry.closest('tr');
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText(/failed/i)).toBeInTheDocument();
  });
});

describe('how each session was signed in (Spec 005 FR-022)', () => {
  it('names the factors that established it', async () => {
    mocked.listSessions.mockResolvedValue([
      session({ auth_factors: ['password', 'totp'] }),
      session({
        id: '66666666-6666-6666-6666-666666666666',
        device_description: 'Chrome on Windows',
        auth_factors: ['password', 'recovery_code'],
      }),
    ]);
    renderSessions();
    expect(await screen.findByText('Password + authenticator app')).toBeInTheDocument();
    expect(screen.getByText('Password + recovery code')).toBeInTheDocument();
  });

  it('marks a password-only session on an account with a second factor', async () => {
    mockedFactors.getOverview.mockResolvedValue(WITH_AUTHENTICATOR);
    mocked.listSessions.mockResolvedValue([session({ auth_factors: ['password'] })]);
    renderSessions();
    expect(await screen.findByText('Password only')).toBeInTheDocument();
  });

  it('says plainly "Password" where no second factor exists to miss', async () => {
    mocked.listSessions.mockResolvedValue([session({ auth_factors: ['password'] })]);
    renderSessions();
    expect(await screen.findByText('Password')).toBeInTheDocument();
    expect(screen.queryByText('Password only')).not.toBeInTheDocument();
  });
});

describe('the second-factor and recovery rows in security activity (Spec 005 T057)', () => {
  it.each([
    ['mfa.factor_activated', 'Second factor added'],
    ['mfa.factor_removed', 'Second factor removed'],
    ['mfa.challenge_failed', 'Second-factor code refused'],
    ['mfa.recovery_code_used', 'Recovery code used'],
    ['recovery.started', 'Delayed recovery started'],
    ['recovery.cancelled', 'Delayed recovery cancelled'],
    ['recovery.completed', 'Delayed recovery completed'],
  ])('%s reads as "%s"', (action, label) => {
    expect(describeAuditAction(action)).toBe(label);
  });
});
