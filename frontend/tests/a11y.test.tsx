/**
 * T135 — accessibility checks across every rendered surface.
 *
 * Three layers, because they fail in different ways:
 *
 * 1. **axe-core** over each page. Catches the structural defects a human reviewer
 *    skims past — an input with no accessible name, a heading level skipped, a
 *    `role` with a missing required attribute, a control that is only a `<div>`.
 * 2. **Keyboard navigation**, asserted by driving `Tab` rather than by reading
 *    markup. A control can be perfectly labelled and still unreachable, and the
 *    delete dialog in particular has a disabled-until-typed button whose focus
 *    behaviour is the thing worth pinning.
 * 3. **Accessible names**, asserted directly over every form control on every
 *    page. axe covers this too, but the direct assertion names the offending
 *    field, and a failure here should say *which* input lost its label.
 *
 * ## On contrast
 *
 * The task text for T135 names contrast alongside keyboard navigation and
 * labels. It is **not asserted here, and cannot be**, for two independent
 * reasons that are worth writing down so nobody adds a fake passing test:
 *
 * * `frontend/src` ships **no stylesheet** — no `.css` file, no styled-components,
 *   no inline `style` props carrying colour. Every surface renders with the
 *   user-agent defaults. There is no authored colour pair to measure.
 * * jsdom implements no layout or paint, so `getComputedStyle` returns no
 *   resolved colours and axe's `color-contrast` rule short-circuits to
 *   "incomplete" rather than pass or fail. Running it here would produce a
 *   green tick that measured nothing — the same false-assurance failure mode
 *   FR-023 exists to prevent on the dashboard.
 *
 * The rule is therefore disabled explicitly below rather than left to
 * short-circuit silently, and `contrastRuleIsUnmeasurable` asserts *why* it is
 * disabled, so the day a stylesheet lands the assumption is re-examined instead
 * of inherited. Contrast belongs to a browser-based check (Playwright,
 * Lighthouse) once there are colours to check.
 */

import axe from 'axe-core';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ConfirmDelete } from '../src/components/ConfirmDelete';
import { DashboardPage } from '../src/pages/Dashboard';
import { ConfirmEmailPage } from '../src/pages/auth/ConfirmEmail';
import { RegisterPage } from '../src/pages/auth/Register';
import { ResetPasswordPage } from '../src/pages/auth/ResetPassword';
import { SignInPage } from '../src/pages/auth/SignIn';
import { ProjectsPage } from '../src/pages/projects/Projects';
import { SessionsPage } from '../src/pages/settings/Sessions';
import { SettingsPage } from '../src/pages/settings/Settings';
import * as accountApi from '../src/services/account';
import * as auth from '../src/services/auth';
import * as dashboardApi from '../src/services/dashboard';
import * as projectsApi from '../src/services/projects';

vi.mock('../src/services/auth', async () => {
  const actual = await vi.importActual<typeof auth>('../src/services/auth');
  return {
    ...actual,
    register: vi.fn(),
    confirmEmail: vi.fn(),
    resendConfirmation: vi.fn(),
    requestPasswordReset: vi.fn(),
    confirmPasswordReset: vi.fn(),
    useAuth: vi.fn(),
  };
});

vi.mock('../src/services/projects', async () => {
  const actual = await vi.importActual<typeof projectsApi>('../src/services/projects');
  return { ...actual, listProjects: vi.fn() };
});

vi.mock('../src/services/dashboard', async () => {
  const actual = await vi.importActual<typeof dashboardApi>('../src/services/dashboard');
  return { ...actual, fetchDashboardSummary: vi.fn() };
});

vi.mock('../src/services/account', async () => {
  const actual = await vi.importActual<typeof accountApi>('../src/services/account');
  return {
    ...actual,
    fetchCurrentUser: vi.fn(),
    listSessions: vi.fn(),
    listSecurityActivity: vi.fn(),
  };
});

const mockedAuth = auth as unknown as {
  useAuth: ReturnType<typeof vi.fn>;
  register: ReturnType<typeof vi.fn>;
  confirmEmail: ReturnType<typeof vi.fn>;
  resendConfirmation: ReturnType<typeof vi.fn>;
  requestPasswordReset: ReturnType<typeof vi.fn>;
  confirmPasswordReset: ReturnType<typeof vi.fn>;
};
const mockedProjects = projectsApi as unknown as { listProjects: ReturnType<typeof vi.fn> };
const mockedDashboard = dashboardApi as unknown as {
  fetchDashboardSummary: ReturnType<typeof vi.fn>;
};
const mockedAccount = accountApi as unknown as {
  fetchCurrentUser: ReturnType<typeof vi.fn>;
  listSessions: ReturnType<typeof vi.fn>;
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

const PROJECT = {
  id: '44444444-4444-4444-4444-444444444444',
  name: 'Acme Corp Engagement',
  description: 'Q3 external assessment',
  status: 'active' as const,
  archived_at: null,
  created_at: '2026-07-30T10:00:00Z',
  updated_at: '2026-07-30T10:00:00Z',
};

beforeEach(() => {
  vi.clearAllMocks();
  window.sessionStorage.clear();
  mockedAuth.useAuth.mockReturnValue({
    authenticated: true,
    ready: true,
    signIn: vi.fn(),
    signOut: vi.fn(),
  });
  // These are called from effects on mount. Leaving them returning `undefined`
  // makes the page throw on `.then`, which fails the scan for a reason that has
  // nothing to do with accessibility.
  mockedAuth.register.mockResolvedValue({ message: 'ok' });
  mockedAuth.confirmEmail.mockResolvedValue({ message: 'confirmed' });
  mockedAuth.resendConfirmation.mockResolvedValue({ message: 'sent' });
  mockedAuth.requestPasswordReset.mockResolvedValue({ message: 'sent' });
  mockedAuth.confirmPasswordReset.mockResolvedValue({ message: 'reset' });
  mockedProjects.listProjects.mockResolvedValue({ items: [PROJECT], next_cursor: null });
  mockedDashboard.fetchDashboardSummary.mockResolvedValue({
    projects: { state: 'available', total: 1, active: 1, archived: 0, recent: [PROJECT] },
    recent_activity: [
      {
        id: '55555555-5555-5555-5555-555555555555',
        action: 'auth.login_succeeded',
        outcome: 'success',
        occurred_at: '2026-07-30T11:00:00Z',
      },
    ],
    scans: { state: 'unavailable', reason: 'not_yet_implemented', available_in: 'spec-004' },
    findings: { state: 'unavailable', reason: 'not_yet_implemented', available_in: 'spec-006' },
  });
  mockedAccount.fetchCurrentUser.mockResolvedValue(USER);
  mockedAccount.listSessions.mockResolvedValue([
    {
      id: '66666666-6666-6666-6666-666666666666',
      is_current: true,
      device_description: 'Chrome on Windows',
      approximate_location: null,
      auth_factors: ['password'],
      issued_at: '2026-07-30T09:00:00Z',
      last_active_at: '2026-07-30T11:00:00Z',
      expires_at: '2026-07-30T11:30:00Z',
    },
  ]);
  mockedAccount.listSecurityActivity.mockResolvedValue({ items: [], next_cursor: null });
});

afterEach(() => {
  vi.restoreAllMocks();
});

/**
 * WCAG 2.1 A and AA, minus the rule jsdom cannot evaluate. See the header note —
 * `color-contrast` is turned off deliberately, not by omission.
 */
async function scan(container: HTMLElement): Promise<axe.AxeResults> {
  return axe.run(container, {
    runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    rules: { 'color-contrast': { enabled: false } },
  });
}

function describeViolations(results: axe.AxeResults): string {
  return results.violations
    .map((v) => {
      const where = v.nodes.map((n) => n.html).join('\n      ');
      return `${v.id} (${v.impact ?? 'unknown'}): ${v.help}\n      ${where}`;
    })
    .join('\n');
}

function at(path: string, element: React.JSX.Element) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="*" element={element} />
      </Routes>
    </MemoryRouter>,
  );
}

/**
 * Each surface, with a settle condition. The settle matters: scanning before the
 * page's first fetch resolves would audit a loading spinner and pass trivially.
 */
const SURFACES: { name: string; mount: () => { container: HTMLElement }; settle: () => Promise<unknown> }[] = [
  {
    name: 'Register',
    mount: () => at('/register', <RegisterPage />),
    settle: () => screen.findByLabelText(/email address/i),
  },
  {
    name: 'Sign in',
    mount: () => at('/sign-in', <SignInPage />),
    settle: () => screen.findByRole('button', { name: /sign in/i }),
  },
  {
    name: 'Confirm email',
    mount: () => at('/confirm-email?token=abc', <ConfirmEmailPage />),
    settle: () => screen.findByRole('heading', { level: 1 }),
  },
  {
    name: 'Reset password (request)',
    mount: () => at('/reset-password', <ResetPasswordPage />),
    settle: () => screen.findByRole('heading', { level: 1 }),
  },
  {
    name: 'Reset password (set new)',
    mount: () => at('/reset-password?token=abc', <ResetPasswordPage />),
    settle: () => screen.findByRole('heading', { level: 1 }),
  },
  {
    name: 'Projects',
    mount: () => at('/projects', <ProjectsPage />),
    settle: () => screen.findByText(PROJECT.name),
  },
  {
    name: 'Dashboard',
    mount: () => at('/', <DashboardPage />),
    settle: () => screen.findByRole('heading', { name: /^scans$/i }),
  },
  {
    name: 'Settings',
    mount: () => at('/settings', <SettingsPage />),
    settle: () => screen.findByDisplayValue('Ada'),
  },
  {
    name: 'Sessions',
    mount: () => at('/settings/sessions', <SessionsPage />),
    settle: () => screen.findByText(/Chrome on Windows/i),
  },
];

describe('axe-core — WCAG 2.1 AA', () => {
  it.each(SURFACES)('$name has no violations', async ({ mount, settle }) => {
    const { container } = mount();
    await settle();

    const results = await scan(container);
    expect(describeViolations(results)).toBe('');
  }, 20_000);

  it('the delete confirmation dialog has no violations', async () => {
    // Scanned separately because it is the only surface with `role="dialog"`, and
    // an incorrectly wired `aria-modal` / `aria-labelledby` pair is invisible
    // to every other test in the suite.
    const { container } = render(
      <ConfirmDelete projectName="Acme Corp Engagement" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    const results = await scan(container);
    expect(describeViolations(results)).toBe('');
  }, 20_000);
});

describe('form controls carry accessible names', () => {
  it.each(SURFACES)('$name labels every input, select and textarea', async ({ mount, settle }) => {
    const { container } = mount();
    await settle();

    const controls = [
      ...container.querySelectorAll<HTMLElement>('input, select, textarea'),
    ].filter((el) => el.getAttribute('type') !== 'hidden');

    const unnamed = controls.filter((el) => {
      const id = el.getAttribute('id');
      const labelled =
        (id !== null && container.querySelector(`label[for="${id}"]`) !== null) ||
        el.getAttribute('aria-label') !== null ||
        el.getAttribute('aria-labelledby') !== null ||
        el.closest('label') !== null;
      return !labelled;
    });

    expect(unnamed.map((el) => el.outerHTML)).toEqual([]);
  });
});

describe('keyboard navigation', () => {
  it('reaches every sign-in control with Tab alone, in visual order', async () => {
    const user = userEvent.setup();
    at('/sign-in', <SignInPage />);

    const email = screen.getByLabelText(/email address/i);
    const password = screen.getByLabelText(/password/i);
    const submit = screen.getByRole('button', { name: /sign in/i });

    await user.tab();
    expect(email).toHaveFocus();
    await user.tab();
    expect(password).toHaveFocus();
    await user.tab();
    expect(submit).toHaveFocus();
  });

  it('submits the sign-in form from the keyboard without reaching for the mouse', async () => {
    const signIn = vi.fn().mockResolvedValue(undefined);
    mockedAuth.useAuth.mockReturnValue({
      authenticated: false,
      ready: true,
      signIn,
      signOut: vi.fn(),
    });
    const user = userEvent.setup();
    at('/sign-in', <SignInPage />);

    await user.tab();
    await user.keyboard('owner@example.com');
    await user.tab();
    await user.keyboard('Recon!Engine7{Enter}');

    await waitFor(() => {
      expect(signIn).toHaveBeenCalledWith('owner@example.com', 'Recon!Engine7');
    });
  });

  it('keeps the destructive button out of the tab order until the typed name matches', async () => {
    // The disabled confirm button is the accessibility half of T097's safety
    // property: a keyboard user must not be able to Tab-Enter their way into a
    // hard delete before the name matches, which is exactly what would happen if
    // the button were merely styled as inactive.
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    render(
      <ConfirmDelete projectName="Acme Corp Engagement" onConfirm={onConfirm} onCancel={vi.fn()} />,
    );

    const confirm = screen.getByRole('button', { name: /delete permanently/i });
    expect(confirm).toBeDisabled();

    const field = screen.getByLabelText(/type .* to confirm/i);
    await user.click(field);
    await user.keyboard('{Tab}{Tab}{Enter}');
    expect(onConfirm).not.toHaveBeenCalled();

    await user.click(field);
    await user.keyboard('Acme Corp Engagement');
    expect(confirm).toBeEnabled();

    confirm.focus();
    await user.keyboard('{Enter}');
    expect(onConfirm).toHaveBeenCalledWith('Acme Corp Engagement');
  });

  it('announces the match state to a screen reader, not only by enabling the button', async () => {
    // A sighted user sees the button light up. Without the described-by hint, a
    // screen-reader user gets no event at all when the name starts matching.
    const user = userEvent.setup();
    render(
      <ConfirmDelete projectName="Acme Corp Engagement" onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );

    const field = screen.getByLabelText(/type .* to confirm/i);
    const hintId = field.getAttribute('aria-describedby');
    expect(hintId).not.toBeNull();

    const hint = document.getElementById(hintId as string);
    expect(hint?.textContent).toMatch(/must match exactly/i);

    await user.click(field);
    await user.keyboard('Acme Corp Engagement');
    expect(hint?.textContent).toMatch(/names match/i);
  });

  it('exposes errors through role="alert" so they are announced, not only shown', async () => {
    mockedAuth.useAuth.mockReturnValue({
      authenticated: false,
      ready: true,
      signIn: vi.fn().mockRejectedValue(new Error('nope')),
      signOut: vi.fn(),
    });
    const user = userEvent.setup();
    at('/sign-in', <SignInPage />);

    await user.type(screen.getByLabelText(/email address/i), 'owner@example.com');
    await user.type(screen.getByLabelText(/password/i), 'wrong-password');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });
});

describe('page structure', () => {
  it.each(SURFACES)('$name has exactly one level-1 heading', async ({ mount, settle }) => {
    // Multiple h1s, or none, leaves a screen-reader user without a reliable
    // "where am I" anchor when they jump by heading.
    mount();
    await settle();
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
  });

  it('the contrast rule is unmeasurable in this environment, and that is asserted not assumed', async () => {
    // Narrowed for Spec 002 (T008). A stylesheet has now landed, so the original
    // assertion — that no authored stylesheet exists — is retired; it recorded *why*
    // contrast was unmeasurable at the time, and half of that reason is now obsolete.
    //
    // The other half still holds and is what this test now pins: Vitest does not
    // process CSS imports (no `css: true` in vite.config.ts), so the token values never
    // reach jsdom, and jsdom implements no layout or paint regardless. axe therefore
    // still cannot resolve a colour pair here, and a green tick from it would still
    // measure nothing.
    //
    // Contrast is measured for real in `tests/contrast.test.ts`, which parses
    // `src/styles/tokens.css` and computes WCAG 2.1 ratios in both appearances. If this
    // test starts failing — because the suite moves to a real browser, or CSS
    // processing is switched on — that is the signal to re-examine whether axe should
    // take the contrast job back, not to loosen the assertion.
    const resolved = [...document.styleSheets].filter((s) => s.cssRules.length > 0);
    expect(resolved, 'jsdom resolved a stylesheet; the premise below may no longer hold').toHaveLength(
      0,
    );

    // axe probes a canvas while deciding whether text is an icon ligature, and
    // jsdom prints an unimplemented-getContext trace for it. Stubbed to keep the
    // suite's output readable — the stub is itself evidence for the claim this
    // test makes, since a real renderer would have answered.
    const getContext = vi
      .spyOn(HTMLCanvasElement.prototype, 'getContext')
      .mockReturnValue(null);

    const { container } = at('/sign-in', <SignInPage />);
    const results = await axe.run(container, { runOnly: ['color-contrast'] });
    getContext.mockRestore();

    // Neither passing nor failing: axe cannot resolve colours without layout.
    expect(results.violations).toHaveLength(0);
    expect(results.passes).toHaveLength(0);
  }, 20_000);
});
