/**
 * T023 / T024 — the two frames.
 *
 * ## Why this file exists when Phase 3 lists no test task
 *
 * The plan's reasoning is that the restyle is presentation over markup the existing suite
 * already queries, so the nine screens prove themselves. That is true of the *styling* and
 * false of these two components, which are new markup with real behaviour behind it — and
 * the measurement said so: `WorkspaceShell` landed at 88.23% with its entire sign-out path
 * uncovered, and `AuthScreen` at **0%**, because nothing consumes it until T027–T030.
 *
 * Both numbers are the shape this project has been burned by three times. `ResetPassword.tsx`
 * — the account-takeover primitive — shipped at 0%. `App.tsx` and `routes.tsx` sat at 0%
 * while `/sign-in` threw in the real application. A component that is written, reviewed, and
 * never executed is indistinguishable from one that works.
 *
 * Sign-out is the specific gap worth naming: it is the control a user reaches for on a
 * shared machine, and it had no test at all.
 *
 * Following `primitives.test.tsx`, **no assertion here reads a class name or a colour.**
 * jsdom implements neither layout nor paint, so such an assertion would measure nothing.
 * Visual truth stays in `contrast.test.ts`, `check-direction.mjs`, and the `/_styleguide`
 * review gate.
 */

import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { WorkspaceShell } from '../src/components/WorkspaceShell';
import { AuthScreen } from '../src/pages/auth/AuthScreen';
import * as accountModule from '../src/services/account';
import * as authModule from '../src/services/auth';

vi.mock('../src/services/account', async () => {
  const actual = await vi.importActual<typeof accountModule>('../src/services/account');
  return { ...actual, fetchCurrentUser: vi.fn() };
});

vi.mock('../src/services/auth', async () => {
  const actual = await vi.importActual<typeof authModule>('../src/services/auth');
  return { ...actual, useAuth: vi.fn() };
});

const mockedAccount = accountModule as unknown as {
  fetchCurrentUser: ReturnType<typeof vi.fn>;
};
const mockedAuth = authModule as unknown as { useAuth: ReturnType<typeof vi.fn> };

const ME = {
  id: '11111111-1111-1111-1111-111111111111',
  email: 'consultant@example.com',
  display_name: 'Sam Rivera',
  status: 'active' as const,
  timezone: 'Europe/London',
  last_login_at: '2026-08-02T22:00:00Z',
  created_at: '2026-07-01T10:00:00Z',
  organization: {
    id: '22222222-2222-2222-2222-222222222222',
    name: 'Acme Security',
    slug: 'acme-security',
    role: 'owner' as const,
  },
};

let signOut: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.clearAllMocks();
  signOut = vi.fn().mockResolvedValue(undefined);
  mockedAuth.useAuth.mockReturnValue({
    authenticated: true,
    ready: true,
    signIn: vi.fn(),
    signOut,
  });
  mockedAccount.fetchCurrentUser.mockResolvedValue(ME);
});

function renderShell(path = '/'): ReturnType<typeof render> {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <WorkspaceShell>
        <main>
          <h1>Dashboard</h1>
        </main>
      </WorkspaceShell>
    </MemoryRouter>,
  );
}

describe('the workspace shell', () => {
  it('renders the page it wraps', async () => {
    renderShell();
    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument();
  });

  it('contributes no second <main>, so the page owns the only one', async () => {
    // Two nested <main> elements is a landmark error axe reports, and `a11y.test.tsx` runs
    // axe over these screens. The shell contributes banner, nav and the readout's region.
    const { container } = renderShell();
    await screen.findByRole('heading', { name: 'Dashboard' });
    expect(container.querySelectorAll('main')).toHaveLength(1);
  });

  it('offers every workspace destination as a named link', async () => {
    renderShell();
    const nav = await screen.findByRole('navigation', { name: /workspace/i });
    for (const label of ['Dashboard', 'Projects', 'Authorizations', 'Settings']) {
      expect(within(nav).getByRole('link', { name: label })).toBeInTheDocument();
    }
  });

  it('marks exactly one destination as the current page', async () => {
    renderShell('/projects');
    const nav = await screen.findByRole('navigation', { name: /workspace/i });
    const current = within(nav)
      .getAllByRole('link')
      .filter((link) => link.getAttribute('aria-current') === 'page');

    expect(current).toHaveLength(1);
    expect(current[0]).toHaveAccessibleName('Projects');
  });

  it('does not mark the dashboard current merely because every path starts with /', async () => {
    // Asserts the behaviour, not the `end` prop that appears to produce it: removing that
    // prop leaves this green, because react-router's prefix test already requires a
    // segment boundary. Recorded so nobody reads this as the `end` flag's guard and
    // deletes it along with the flag.
    renderShell('/settings');
    const nav = await screen.findByRole('navigation', { name: /workspace/i });
    expect(within(nav).getByRole('link', { name: 'Dashboard' })).not.toHaveAttribute(
      'aria-current',
    );
  });

  it('names the current organization once /me resolves', async () => {
    renderShell();
    expect(await screen.findByText('Acme Security')).toBeInTheDocument();
  });

  it('reports the context strip busy while /me is in flight', async () => {
    mockedAccount.fetchCurrentUser.mockReturnValue(new Promise(() => undefined));
    renderShell();
    const strip = await screen.findByRole('region', { name: /current context/i });
    expect(strip).toHaveAttribute('aria-busy', 'true');
  });

  it('says the organization is unavailable rather than guessing when /me fails', async () => {
    // The tenant boundary is the one place this interface may not be ambiguous. An empty
    // strip is safe; a wrong or remembered name is what makes someone act on the wrong
    // client's data.
    mockedAccount.fetchCurrentUser.mockRejectedValue(new Error('offline'));
    renderShell();
    expect(await screen.findByText(/unavailable/i)).toBeInTheDocument();
    expect(screen.queryByText('Acme Security')).not.toBeInTheDocument();
  });

  it('states that no project is selected rather than inventing one', async () => {
    // There is no current-project concept in this product yet. Defaulting to the first
    // project, or to the last one visited, would put a value in the readout that nothing
    // in the data model supports.
    renderShell();
    const strip = await screen.findByRole('region', { name: /current context/i });
    expect(within(strip).getByText(/none selected/i)).toBeInTheDocument();
  });

  /* Sign-out moved behind the account menu, so these three go through it.
   *
   * They are kept at the *shell* level rather than folded into `account-menu.test.tsx`,
   * which owns the disclosure's own behaviour. What is asserted here is the wiring: that the
   * signed-in frame still offers a way out, reachable from a cold render of the shell with
   * nothing else on screen. A menu that worked perfectly in isolation and was never rendered
   * by the shell would leave every one of its own tests green — which is the exact failure
   * this file's header was written about. */

  it('reaches sign out through the account menu', async () => {
    const user = userEvent.setup();
    renderShell();

    await user.click(await screen.findByRole('button', { name: /^menu$/i }));
    await user.click(screen.getByRole('button', { name: /sign out/i }));

    await waitFor(() => {
      expect(signOut).toHaveBeenCalledTimes(1);
    });
  });

  it('keeps sign out out of reach until the menu is opened', async () => {
    // The disclosure has to actually disclose. A panel left mounted and merely hidden with
    // CSS would keep its five radios and this button in the tab order of every signed-in
    // screen, which is a closed menu that is still fully operable.
    renderShell();
    await screen.findByRole('button', { name: /^menu$/i });

    expect(screen.queryByRole('button', { name: /sign out/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: /^dark$/i })).not.toBeInTheDocument();
  });

  it('announces a failed sign out and leaves the control usable', async () => {
    // A silent failure here tells the user they are signed out when they are not — the
    // worst possible lie on a shared machine. The menu stays open to hold the message:
    // below 768px it is a sheet over a scrim, so a notice rendered behind it is a notice
    // nobody reads.
    signOut.mockRejectedValue(new Error('offline'));
    const user = userEvent.setup();
    renderShell();

    await user.click(await screen.findByRole('button', { name: /^menu$/i }));
    await user.click(screen.getByRole('button', { name: /sign out/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/could not end your session/i);
    expect(screen.getByRole('button', { name: /sign out/i })).toBeEnabled();
  });
});

describe('the signed-out frame', () => {
  it('renders its title as the screen heading', () => {
    render(
      <MemoryRouter>
        <AuthScreen title="Sign in">
          <form />
        </AuthScreen>
      </MemoryRouter>,
    );
    // The four auth pages are found by this query across the existing suite; the frame is
    // what must keep answering it once T027–T030 hand it the heading.
    expect(screen.getByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument();
  });

  it('carries the product mark, so a signed-out screen is the same product', () => {
    render(
      <MemoryRouter>
        <AuthScreen title="Sign in">
          <form />
        </AuthScreen>
      </MemoryRouter>,
    );
    expect(screen.getByText('Recon')).toBeInTheDocument();
  });

  it('renders the form and the recovery route it is given', () => {
    render(
      <MemoryRouter>
        <AuthScreen title="Sign in" intro="Use the address you registered with." footer={<a href="/reset-password">Forgot your password?</a>}>
          <label htmlFor="email">Email address</label>
          <input id="email" />
        </AuthScreen>
      </MemoryRouter>,
    );

    expect(screen.getByLabelText('Email address')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /forgot your password/i })).toBeInTheDocument();
    expect(screen.getByText(/use the address you registered with/i)).toBeInTheDocument();
  });

  it('omits the intro and the footer when a screen supplies neither', () => {
    const { container } = render(
      <MemoryRouter>
        <AuthScreen title="Confirm your email">
          <p>Checking your link…</p>
        </AuthScreen>
      </MemoryRouter>,
    );

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Confirm your email');
    expect(container.querySelectorAll('a')).toHaveLength(0);
  });
});
