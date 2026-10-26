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
 * labels. It is **not asserted here, and cannot be** — but the reason has
 * narrowed, and the narrowing is the point (T009).
 *
 * This note used to give two reasons. The first was that `frontend/src` shipped
 * **no stylesheet at all**, so there was no authored colour pair to measure.
 * That stopped being true when Spec 002 landed `src/styles/tokens.css`.
 *
 * The second reason still holds and is the whole of it now: jsdom implements no
 * layout or paint, so `getComputedStyle` returns no resolved colours and axe's
 * `color-contrast` rule short-circuits to "incomplete" rather than pass or fail.
 * Running it here would produce a green tick that measured nothing — the same
 * false-assurance failure mode FR-023 exists to prevent on the dashboard.
 *
 * The rule is therefore disabled explicitly below rather than left to
 * short-circuit silently, and `contrastRuleIsUnmeasurable` asserts *why* it is
 * disabled rather than leaving it inherited.
 *
 * **Contrast is measured in `frontend/tests/contrast.test.ts`.** It parses the
 * shipped token file and computes WCAG 2.1 ratios arithmetically, which needs no
 * browser at all — the Playwright/Lighthouse plan this note used to carry turned
 * out to be solving the wrong half of the problem.
 */

import axe from 'axe-core';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AccountMenu } from '../src/components/AccountMenu';
import { ConfirmDelete } from '../src/components/ConfirmDelete';
import { InstrumentPanel } from '../src/components/InstrumentPanel';
import { DashboardPage } from '../src/pages/Dashboard';
import { ConfirmEmailPage } from '../src/pages/auth/ConfirmEmail';
import { RegisterPage } from '../src/pages/auth/Register';
import { ResetPasswordPage } from '../src/pages/auth/ResetPassword';
import { CancelRecoveryPage } from '../src/pages/auth/CancelRecovery';
import { SecondFactorPage } from '../src/pages/auth/SecondFactor';
import { SignInPage } from '../src/pages/auth/SignIn';
import { StartRecoveryPage } from '../src/pages/auth/StartRecovery';
import { GrantsPage } from '../src/pages/grants/Grants';
import { Exclusions } from '../src/pages/targets/Exclusions';
import { ProjectsPage } from '../src/pages/projects/Projects';
import { ScanDetailPage } from '../src/pages/scans/ScanDetail';
import { EnrollFactorPage } from '../src/pages/settings/EnrollFactor';
import { SecurityPage } from '../src/pages/settings/Security';
import { SessionsPage } from '../src/pages/settings/Sessions';
import { SettingsPage } from '../src/pages/settings/Settings';
import { Styleguide } from '../src/pages/styleguide/Styleguide';
import * as accountApi from '../src/services/account';
import * as auth from '../src/services/auth';
import * as dashboardApi from '../src/services/dashboard';
import * as factorsApi from '../src/services/factors';
import * as grantsApi from '../src/services/grants';
import * as projectsApi from '../src/services/projects';
import * as scansApi from '../src/services/scans';
import * as targetsApi from '../src/services/targets';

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

// Spec 005 T059 — the second-factor overview, read by Security, Sessions and enrollment.
vi.mock('../src/services/factors', async () => {
  const actual = await vi.importActual<typeof factorsApi>('../src/services/factors');
  return { ...actual, getOverview: vi.fn() };
});

vi.mock('../src/services/projects', async () => {
  const actual = await vi.importActual<typeof projectsApi>('../src/services/projects');
  return { ...actual, listProjects: vi.fn() };
});

vi.mock('../src/services/targets', async () => {
  const actual = await vi.importActual<typeof targetsApi>('../src/services/targets');
  return {
    ...actual,
    createTarget: vi.fn(),
    fetchAttestationStatement: vi.fn(),
    listTargets: vi.fn(),
    fetchTarget: vi.fn(),
    issueChallenge: vi.fn(),
  };
});

/**
 * Mocked for two surfaces, not one. `GrantsPage` obviously needs it — but so does the
 * target detail panel, which grew an `AttachGrant` block at T092a and now reads the
 * organization's live grants on mount. An unmocked module there would leave the panel's
 * fetch unresolved and the axe scan auditing a "Loading your authorizations…" line, which
 * passes while asserting nothing about the control it was supposed to cover.
 */
vi.mock('../src/services/grants', async () => {
  const actual = await vi.importActual<typeof grantsApi>('../src/services/grants');
  return {
    ...actual,
    listGrants: vi.fn(),
    fetchGrant: vi.fn(),
    recordGrant: vi.fn(),
    revokeGrant: vi.fn(),
    attachGrant: vi.fn(),
    detachGrant: vi.fn(),
  };
});

vi.mock('../src/services/dashboard', async () => {
  const actual = await vi.importActual<typeof dashboardApi>('../src/services/dashboard');
  return { ...actual, fetchDashboardSummary: vi.fn() };
});

// Spec 004 T078, T091 — the project page and the target panel each hold a scan history.
// One scan in each terminal state, so axe audits a populated table in which Blocked and
// Failed sit side by side: they are the two outcomes the clarified spec keeps apart, and
// the rows where a state label, a reason and a Retry action all have to be distinguishable.
const SCAN_BASE = {
  project_id: '11111111-1111-1111-1111-111111111111',
  target_id: '88888888-8888-8888-8888-888888888888',
  target_value: 'acme-fixture.com',
  basis: { form: 'ownership', grant_id: null },
  created_by: { id: '99999999-9999-9999-9999-999999999999', display_name: 'Ada' },
  attempt_count: 1,
  correlation_id: '66666666-6666-6666-6666-666666666666',
  created_at: '2026-07-30T12:00:00Z',
  started_at: '2026-07-30T12:00:01Z',
  finished_at: '2026-07-30T12:05:01Z',
} as const;

const TERMINAL_SCANS = [
  { ...SCAN_BASE, id: '77777777-7777-7777-7777-777777777771', state: 'succeeded', reason: null },
  {
    ...SCAN_BASE,
    id: '77777777-7777-7777-7777-777777777772',
    state: 'failed',
    reason: 'retries_exhausted',
    attempt_count: 4,
  },
  {
    ...SCAN_BASE,
    id: '77777777-7777-7777-7777-777777777773',
    state: 'blocked',
    reason: 'target_no_longer_eligible',
    eligibility_reason: 'grant_lapsed',
  },
  {
    ...SCAN_BASE,
    id: '77777777-7777-7777-7777-777777777774',
    state: 'cancelled',
    reason: 'cancelled_by_user',
    cancelled_by: { id: '99999999-9999-9999-9999-999999999999', display_name: 'Ada' },
  },
];

/** A scan's detail in `state`: its transitions and attempts, as the API sends them. */
function scanDetail(state: 'running' | 'succeeded' | 'failed' | 'blocked') {
  const base = TERMINAL_SCANS.find((s) => s.state === state) ?? {
    ...SCAN_BASE,
    id: '77777777-7777-7777-7777-777777777770',
    state: 'running',
    reason: null,
    finished_at: null,
  };
  const ended = state !== 'running';
  return {
    ...base,
    retried_by_scan_id: null,
    transitions: [
      { from_state: null, to_state: 'queued', occurred_at: '2026-07-30T12:00:00Z' },
      {
        from_state: 'queued',
        to_state: 'running',
        attempt: 1,
        occurred_at: '2026-07-30T12:00:01Z',
      },
      ...(ended
        ? [
            {
              from_state: 'running',
              to_state: state,
              reason: base.reason,
              attempt: 1,
              occurred_at: '2026-07-30T12:05:01Z',
            },
          ]
        : []),
    ],
    attempts: [
      {
        number: 1,
        started_at: '2026-07-30T12:00:01Z',
        ended_at: ended ? '2026-07-30T12:05:01Z' : null,
        outcome: ended ? (state === 'failed' ? 'transient_error' : state) : null,
        error_code: state === 'failed' ? 'servfail' : null,
        resolved_addresses: state === 'succeeded' ? ['8.8.8.8'] : [],
      },
    ],
  };
}

vi.mock('../src/services/scans', async () => {
  const actual =
    await vi.importActual<typeof import('../src/services/scans')>('../src/services/scans');
  return {
    ...actual,
    listScans: vi.fn(),
  };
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
const mockedFactors = factorsApi as unknown as { getOverview: ReturnType<typeof vi.fn> };

const FACTOR_OVERVIEW = {
  factors: [
    {
      kind: 'totp',
      proved_at: '2026-10-23T10:00:00Z',
      last_used_at: null,
      phone_last_digits: null,
    },
    {
      kind: 'sms_code',
      proved_at: '2026-10-24T10:00:00Z',
      last_used_at: null,
      phone_last_digits: '23',
    },
  ],
  recovery_codes_remaining: 7,
  recovery: null,
  enrollable: ['totp', 'sms_code', 'email_code'],
};

const CHALLENGE = {
  second_factor_required: true as const,
  methods: ['totp', 'sms_code', 'recovery_code'],
  phone_last_digits: '23',
  expires_in: 300,
  recovery_pending: true,
};
const mockedTargets = targetsApi as unknown as {
  fetchAttestationStatement: ReturnType<typeof vi.fn>;
  listTargets: ReturnType<typeof vi.fn>;
  fetchTarget: ReturnType<typeof vi.fn>;
  issueChallenge: ReturnType<typeof vi.fn>;
};
const mockedGrants = grantsApi as unknown as {
  listGrants: ReturnType<typeof vi.fn>;
  fetchGrant: ReturnType<typeof vi.fn>;
  recordGrant: ReturnType<typeof vi.fn>;
  revokeGrant: ReturnType<typeof vi.fn>;
  attachGrant: ReturnType<typeof vi.fn>;
  detachGrant: ReturnType<typeof vi.fn>;
};
const mockedScans = scansApi as unknown as { listScans: ReturnType<typeof vi.fn> };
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

/**
 * A target the list can render, with `next_cursor` set so the pager's control is on screen
 * rather than removed — an exhausted pager scans nothing, and the button is the part of
 * that pattern with states to get wrong.
 */
const TARGET = {
  id: '77777777-7777-7777-7777-777777777777',
  project_id: PROJECT.id,
  kind: 'domain' as const,
  value: 'app.example-fixture.com',
  status: 'unverified' as const,
  authorization_basis: null,
  scan_eligible: false,
  exclusion_count: 0,
  labels: ['prod'],
  version: 1,
  created_at: '2026-08-11T10:00:00Z',
  updated_at: '2026-08-11T10:00:00Z',
};

/** The detail the panel fetches for `target` — the list row plus what only detail carries. */
function targetDetail<T extends { kind: string; value: string }>(target: T) {
  return {
    ...target,
    raw_value: target.kind === 'domain' ? 'App.Example-Fixture.COM' : target.value,
    note: null,
    attestation: {
      attested_by: { id: USER.id },
      attested_at: '2026-08-11T10:00:00Z',
      statement_text: 'I confirm that I am authorized to test this fixture target.',
      statement_version: '2026-08-09',
    },
    verification: null,
    exclusions: [],
  };
}

/**
 * T128 — a netblock, for the two things Phase 9 put on screen that no domain row has: the
 * "Addresses" row and the sentence standing in for an ownership challenge (FR-026).
 * `1.1.1.0/24` is routable for the reason `backend/tests/conftest.py` gives.
 */
const RANGE_TARGET = {
  ...TARGET,
  id: '77777777-8888-7777-7777-777777777777',
  kind: 'range' as const,
  value: '1.1.1.0/24',
  address_count: 256,
};

/**
 * A live grant, so the attach control on the target detail panel renders its `<select>`
 * rather than the "you hold nothing in force" sentence. The empty case has no combobox in
 * it, so scanning it would leave the one new form control of US4 unaudited.
 */
const GRANT = {
  id: '88888888-8888-8888-8888-888888888888',
  kind: 'bounty_program' as const,
  name: 'Acme Public Bug Bounty',
  evidence: { kind: 'url' as const, ref: 'https://acme.example/security/bounty' },
  scope_statement: 'Everything under acme, plus the published netblock.',
  effective_from: '2026-08-01T00:00:00Z',
  expires_at: '2026-11-01T00:00:00Z',
  revoked_at: null,
  state: 'live' as const,
  scope_count: 2,
  attached_target_count: 1,
};

beforeEach(() => {
  vi.clearAllMocks();
  window.sessionStorage.clear();
  mockedFactors.getOverview.mockResolvedValue(FACTOR_OVERVIEW);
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
  mockedTargets.fetchAttestationStatement.mockResolvedValue({
    text: 'I confirm that I am authorized to test this fixture target.',
    version: '2026-08-09',
  });
  mockedTargets.listTargets.mockResolvedValue({ items: [TARGET], next_cursor: 'next-page' });
  mockedTargets.fetchTarget.mockResolvedValue(targetDetail(TARGET));
  mockedTargets.issueChallenge.mockResolvedValue({
    id: '11111111-2222-3333-4444-555555555555',
    method: 'dns_txt',
    expected_record: 'recon-verify=fixture-token-not-a-real-secret',
    record_name: '_recon-verify.app.example-fixture.com',
    expires_at: '2026-08-19T10:00:00Z',
  });
  // `next_cursor` set for the same reason the target list's is: an exhausted pager removes
  // its control, and the button is the part of that pattern with states to get wrong.
  mockedGrants.listGrants.mockResolvedValue({ items: [GRANT], next_cursor: 'next-page' });
  mockedGrants.fetchGrant.mockResolvedValue({
    ...GRANT,
    scope: [
      { id: '99999999-1111-1111-1111-111111111111', kind: 'domain', value: 'acme-fixture.com' },
      { id: '99999999-2222-2222-2222-222222222222', kind: 'range', value: '1.1.1.0/24' },
    ],
    exclusions: [],
  });
  mockedGrants.recordGrant.mockResolvedValue(GRANT);
  mockedGrants.revokeGrant.mockResolvedValue({ ...GRANT, state: 'revoked' });
  mockedGrants.attachGrant.mockResolvedValue({});
  mockedGrants.detachGrant.mockResolvedValue({});
  mockedScans.listScans.mockResolvedValue({ items: TERMINAL_SCANS, next_cursor: null });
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
    scans: {
      state: 'available',
      active_count: 0,
      recent: [
        {
          id: '77777777-7777-7777-7777-777777777777',
          project_id: '11111111-1111-1111-1111-111111111111',
          target_id: '88888888-8888-8888-8888-888888888888',
          target_value: 'acme-fixture.com',
          state: 'blocked',
          reason: 'denied_by_denylist',
          basis: { form: 'ownership', grant_id: null },
          created_by: { id: '99999999-9999-9999-9999-999999999999', display_name: 'Ada' },
          attempt_count: 1,
          correlation_id: '66666666-6666-6666-6666-666666666666',
          created_at: '2026-07-30T12:00:00Z',
          started_at: '2026-07-30T12:00:01Z',
          finished_at: '2026-07-30T12:00:03Z',
        },
      ],
      blocked_count_30d: 1,
      failed_count_30d: 0,
    },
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
  vi.unstubAllGlobals();
  document.documentElement.removeAttribute('data-appearance');
  document.documentElement.removeAttribute('data-density');
});

/* ------------------------------------------------------------------ *
 * T040 — the four presentations.
 *
 * FR-017 and FR-018 put every screen into two appearances and two densities, so "this
 * screen is accessible" is a claim about four renderings rather than one.
 *
 * **What this matrix can and cannot catch, stated plainly.** jsdom applies no stylesheet —
 * CSS modules resolve to empty objects here — so setting these attributes changes no
 * computed style, and re-running axe over the same DOM four times would be four identical
 * results. That is not what these assertions are for.
 *
 * They are for the DOM *differing* when it must not. R10 forbids a component branching on
 * density in JavaScript, and the way that rule gets broken is a well-meaning
 * `density === 'compact' ? <TightRow/> : <Row/>` — which would produce different markup,
 * different labels, or a different tab order in one presentation and pass every test that
 * only ever renders the default. The presentation-invariance test below is the direct form
 * of that check; running axe and the keyboard walk in each presentation is the belt to its
 * braces, and costs a few seconds.
 *
 * The colours themselves stay in `contrast.test.ts`, which measures both palettes
 * arithmetically. This file still cannot see a colour.
 * ------------------------------------------------------------------ */

const PRESENTATIONS = [
  { appearance: 'light', density: 'comfortable' },
  { appearance: 'light', density: 'compact' },
  { appearance: 'dark', density: 'comfortable' },
  { appearance: 'dark', density: 'compact' },
] as const;

function present(appearance: string, density: string): void {
  document.documentElement.setAttribute('data-appearance', appearance);
  document.documentElement.setAttribute('data-density', density);
}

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

/** Into the target list and onto one row, the way a user reaches the detail panel. */
async function openTargetDetail(value: string) {
  const user = userEvent.setup();
  const [open] = await screen.findAllByRole('button', { name: /add target/i });
  if (open === undefined) throw new Error('no row offered an "Add target" button');
  await user.click(open);
  await user.click(await screen.findByText(value));
  await screen.findByRole('heading', { name: value, level: 2 });
  return user;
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

/** `at`, with navigation state: the second step and recovery are reached carrying one. */
function atWith(path: string, element: React.JSX.Element, state: unknown) {
  return render(
    <MemoryRouter initialEntries={[{ pathname: path, state }]}>
      <Routes>
        <Route path="*" element={element} />
      </Routes>
    </MemoryRouter>,
  );
}

/**
 * Spec 005 T059 — the second-factor screens, in their busiest states: a choice of three
 * methods with a pending recovery announced, recovery explained, the cancel link answered,
 * Security with two factors, and SMS setup asking for the number.
 *
 * **Their own list, swept by their own tests,** rather than appended to `SURFACES`: the
 * four presentation sweeps over `SURFACES` already run close to their 60 s limit on a
 * loaded machine (Phase 5's checkpoint recorded them timing out there), and five more
 * surfaces would make that failure routine. The rules applied are the same.
 */
const SECOND_FACTOR_SURFACES: typeof SURFACES = [
  {
    name: 'Second step (choice, recovery pending)',
    mount: () => atWith('/sign-in/second-factor', <SecondFactorPage />, { challenge: CHALLENGE }),
    settle: () => screen.findByRole('group', { name: 'How do you want to get your code?' }),
  },
  {
    name: 'Start recovery',
    mount: () => atWith('/sign-in/recover', <StartRecoveryPage />, { challenge: CHALLENGE }),
    settle: () => screen.findByRole('button', { name: 'Start recovery' }),
  },
  {
    name: 'Cancel recovery',
    mount: () => at('/recovery/cancel', <CancelRecoveryPage />),
    settle: () => screen.findByText(/If a recovery was pending for this link/),
  },
  {
    name: 'Security',
    mount: () => at('/settings/security', <SecurityPage />),
    settle: () => screen.findByRole('button', { name: 'Generate new codes' }),
  },
  {
    name: 'Add text message codes',
    mount: () => at('/settings/security/enroll?kind=sms_code', <EnrollFactorPage />),
    settle: () => screen.findByLabelText('Phone number'),
  },
];

/**
 * Each surface, with a settle condition. The settle matters: scanning before the
 * page's first fetch resolves would audit a loading spinner and pass trivially.
 */
const SURFACES: {
  name: string;
  mount: () => { container: HTMLElement };
  settle: () => Promise<unknown>;
}[] = [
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
  /**
   * T045 — the add-target screen, scanned **in place** rather than as a detached component.
   *
   * The form is a section of the projects page, so mounting it alone would audit a fragment
   * with no `h1` and no surrounding landmarks — and the structural rules below are exactly
   * the ones that only mean something about a whole page. Opening it through its own button
   * also removes the objection that a walk tests the button rather than the surface: if the
   * form stops rendering, `settle` never resolves and this fails rather than passing over an
   * empty scan.
   *
   * It is the first shipped surface with a checkbox — the pattern Spec 002 found three
   * hand-rolled copies of and extracted `Choice` to end.
   */
  {
    name: 'Add target',
    mount: () => at('/projects', <ProjectsPage />),
    settle: async () => {
      const user = userEvent.setup();
      const [open] = await screen.findAllByRole('button', { name: /add target/i });
      if (open === undefined) throw new Error('no row offered an "Add target" button');
      await user.click(open);
      return screen.findByRole('checkbox', { name: /i confirm the statement/i });
    },
  },
  /**
   * T061 — the two US2 reading screens, scanned in place for the reason "Add target" gives.
   *
   * They are also the first surfaces to put `Table`'s sort control, `Pager` and `ValueCard`
   * in front of axe **with real data**. The styleguide covers their states; this covers them
   * composed into a page with a heading structure, landmarks and a live region around them.
   */
  {
    name: 'Target list',
    mount: () => at('/projects', <ProjectsPage />),
    settle: async () => {
      const user = userEvent.setup();
      const [open] = await screen.findAllByRole('button', { name: /add target/i });
      if (open === undefined) throw new Error('no row offered an "Add target" button');
      await user.click(open);
      // Scoped to the targets table: the project's scan history beside it has a "Target"
      // column too.
      const table = await screen.findByRole('table', { name: /targets in .*eligibility/i });
      return within(table).getByRole('columnheader', { name: 'Target' });
    },
  },
  {
    name: 'Target detail',
    mount: () => at('/projects', <ProjectsPage />),
    settle: async () => {
      const user = userEvent.setup();
      const [open] = await screen.findAllByRole('button', { name: /add target/i });
      if (open === undefined) throw new Error('no row offered an "Add target" button');
      await user.click(open);
      // Opened through the row, so a list that stops offering a way in fails here rather
      // than passing over a panel nobody can reach.
      await user.click(await screen.findByText('app.example-fixture.com'));
      return screen.findByRole('heading', { name: 'app.example-fixture.com', level: 2 });
    },
  },
  /**
   * T076 — the verification screen, reached the way a user reaches it.
   *
   * Mounted through the detail panel rather than directly, which is the same rule the
   * target detail surface above follows and it earns its keep twice here: the panel is
   * offered only for a domain (FR-026), so a regression that offered it for an address —
   * or stopped offering it at all — fails here rather than passing over a component
   * nobody can open.
   *
   * It is also the first surface to put a readonly field with its own copy button and a
   * `role="status"` result in front of axe. That trio is where an accessible name goes
   * missing: two copy buttons on one screen reading "Copy" and "Copy" are correctly
   * labelled to axe and useless to a screen-reader user, which is why they carry
   * `aria-label`s naming what they copy.
   */
  {
    name: 'Verify target',
    mount: () => at('/projects', <ProjectsPage />),
    settle: async () => {
      const user = userEvent.setup();
      const [open] = await screen.findAllByRole('button', { name: /add target/i });
      if (open === undefined) throw new Error('no row offered an "Add target" button');
      await user.click(open);
      await user.click(await screen.findByText('app.example-fixture.com'));
      await user.click(await screen.findByRole('button', { name: /verify ownership/i }));
      await user.click(await screen.findByRole('button', { name: /get the record to publish/i }));
      return screen.findByLabelText('Record value');
    },
  },
  /**
   * T093 — the authorizations screen (US4).
   *
   * One surface rather than three, because the page mounts the record form and the list
   * together and that is how a user meets them. The detail panel is opened below, through
   * the row, for the reason the target detail surface gives: a panel scanned in isolation
   * is a panel that can pass while being unreachable.
   *
   * It brings the first `<select>` in the product and the first `<textarea>` pair whose
   * two members differ only in what their labels claim — "In scope" and "Scope as
   * published" — which is exactly the shape that ships with one `htmlFor` pointing at the
   * wrong control.
   */
  {
    name: 'Authorizations',
    mount: () => at('/grants', <GrantsPage />),
    settle: () => screen.findByLabelText(/in scope/i),
  },
  {
    name: 'Authorization detail',
    mount: () => at('/grants', <GrantsPage />),
    settle: async () => {
      const user = userEvent.setup();
      await user.click(await screen.findByText('Acme Public Bug Bounty'));
      return screen.findByRole('list', { name: 'Scope entries' });
    },
  },
  /**
   * T128 — the Phase 8 and Phase 9 compositions no surface above reaches.
   *
   * The edit form is on the target detail panel from the start, so the scan above already
   * covers it. What it never opens is the delete dialog **inside** the panel — the
   * standalone `ConfirmDelete` scan below is a project's, with no heading structure around
   * it — nor a retired row, whose lifecycle block is different prose and a different
   * control, nor a range, whose detail swaps the challenge for a sentence and adds a row.
   */
  {
    name: 'Delete target',
    mount: () => at('/projects', <ProjectsPage />),
    settle: async () => {
      const user = await openTargetDetail(TARGET.value);
      await user.click(screen.getByRole('button', { name: /delete permanently/i }));
      return screen.findByRole('dialog');
    },
  },
  {
    name: 'Retired target',
    mount: () => {
      const retired = { ...TARGET, status: 'retired' as const };
      mockedTargets.listTargets.mockResolvedValue({ items: [retired], next_cursor: null });
      mockedTargets.fetchTarget.mockResolvedValue(targetDetail(retired));
      return at('/projects', <ProjectsPage />);
    },
    settle: async () => {
      await openTargetDetail(TARGET.value);
      return screen.findByRole('button', { name: /restore this target/i });
    },
  },
  {
    name: 'Range target',
    mount: () => {
      mockedTargets.listTargets.mockResolvedValue({ items: [RANGE_TARGET], next_cursor: null });
      mockedTargets.fetchTarget.mockResolvedValue(targetDetail(RANGE_TARGET));
      return at('/projects', <ProjectsPage />);
    },
    settle: async () => {
      await openTargetDetail(RANGE_TARGET.value);
      return screen.findByText('Addresses');
    },
  },
  {
    name: 'Add target (range)',
    mount: () => at('/projects', <ProjectsPage />),
    settle: async () => {
      const user = userEvent.setup();
      const [open] = await screen.findAllByRole('button', { name: /add target/i });
      if (open === undefined) throw new Error('no row offered an "Add target" button');
      await user.click(open);
      // Scoped to the form's own group: the list's kind filter beside it has a `range` too.
      const kind = await screen.findByRole('group', { name: 'Kind' });
      await user.click(within(kind).getByRole('radio', { name: 'range' }));
      return within(kind).findByRole('radio', { name: 'range', checked: true });
    },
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
  /**
   * The styleguide, added 2026-08-07 after a review found `aria-selected` on `ValueCard`'s
   * `<article>` — invalid there, so the state was announced to nobody while reading correctly
   * in the source. The nine surfaces above could not have caught it: no production screen
   * renders that card, and this list was production screens only.
   *
   * That is the general hole, not one component's slip. A primitive built ahead of its caller
   * — which the contract obliges this spec to do — is outside an axe sweep that only walks
   * shipped pages, and it stays outside for exactly as long as it goes unused, which is when
   * nobody is looking at it. `/_styleguide` renders every pattern in every contracted state,
   * so scanning it is the cheapest way to hold primitives to the bar their callers are held
   * to before a caller exists.
   */
  /**
   * Spec 004 T091 — the two histories, settled on their own tables. The target list and
   * target detail surfaces above already contain them, but settle before they load, so
   * without these axe may audit a "Loading scans…" line and pass over the table.
   */
  {
    name: 'Project scan history',
    mount: () => at('/projects', <ProjectsPage />),
    settle: async () => {
      const user = userEvent.setup();
      const [open] = await screen.findAllByRole('button', { name: /add target/i });
      if (open === undefined) throw new Error('no row offered an "Add target" button');
      await user.click(open);
      const history = await screen.findByRole('region', { name: /^scans in /i });
      return within(history).findAllByText('acme-fixture.com');
    },
  },
  {
    name: 'Target scan history',
    mount: () => {
      // Set here, not inherited: in the four-presentation loops nothing resets between
      // surfaces, and the retired and range surfaces above leave their own targets behind.
      mockedTargets.listTargets.mockResolvedValue({ items: [TARGET], next_cursor: null });
      mockedTargets.fetchTarget.mockResolvedValue(targetDetail(TARGET));
      return at('/projects', <ProjectsPage />);
    },
    settle: async () => {
      await openTargetDetail('app.example-fixture.com');
      // The target's own history has no target column, so it settles on its table.
      const history = await screen.findByRole('region', { name: 'Scan history' });
      return within(history).findByRole('table');
    },
  },
  ...(['running', 'succeeded', 'failed', 'blocked'] as const).map((state) => ({
    name: `Scan detail (${state})`,
    mount: () => {
      // At the network, not the module: `useScan` calls `fetchScan` inside its own module,
      // where a mocked export never reaches. `scan-polling.test.tsx` stubs it the same way.
      const detail = scanDetail(state);
      vi.stubGlobal(
        'fetch',
        vi.fn(() =>
          Promise.resolve(
            new Response(JSON.stringify(detail), {
              status: 200,
              headers: { 'Content-Type': 'application/json' },
            }),
          ),
        ),
      );
      return at(`/scans?id=${detail.id}`, <ScanDetailPage />);
    },
    settle: () => screen.findByRole('heading', { name: 'Scan of acme-fixture.com', level: 1 }),
  })),
  {
    name: 'Styleguide',
    mount: () => at('/_styleguide', <Styleguide />),
    settle: () => screen.findByRole('heading', { level: 1 }),
  },
];

describe('axe-core — WCAG 2.1 AA', () => {
  it.each(SURFACES)(
    '$name has no violations',
    async ({ mount, settle }) => {
      const { container } = mount();
      await settle();

      const results = await scan(container);
      expect(describeViolations(results)).toBe('');
    },
    20_000,
  );

  it.each(PRESENTATIONS)(
    'every surface is clean in $appearance / $density',
    async ({ appearance, density }) => {
      present(appearance, density);

      for (const { name, mount, settle } of SURFACES) {
        const { container } = mount();
        await settle();

        const results = await scan(container);
        // The surface name is folded into the message rather than into the test name: one
        // test per presentation keeps the matrix at four runs instead of thirty-six, and a
        // failure still says which screen and which presentation.
        expect(`${name}: ${describeViolations(results)}`).toBe(`${name}: `);
        cleanup();
      }
    },
    60_000,
  );

  it('the delete confirmation dialog has no violations', async () => {
    // Scanned separately because it is the only surface with `role="dialog"`, and
    // an incorrectly wired `aria-modal` / `aria-labelledby` pair is invisible
    // to every other test in the suite.
    const { container } = render(
      <ConfirmDelete
        subject="Acme Corp Engagement"
        noun="project"
        reversibleAlternative="archive"
        onConfirm={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    const results = await scan(container);
    expect(describeViolations(results)).toBe('');
  }, 20_000);

  it('exclusion management has no violations, empty or populated', async () => {
    // T104. Scanned in both states because they are different documents: empty, it is a
    // sentence and a form; populated, it is a list whose every row carries a control that
    // puts hosts back in scope. Those controls are named after the host rather than
    // "Remove" — a rule no behavioural test can see, because a duplicated accessible name
    // is perfectly clickable and only fails a user who cannot see which row they are in.
    const { container } = render(
      <Exclusions
        owner={{ level: 'target', projectId: PROJECT.id, targetId: TARGET.id }}
        exclusions={[]}
        onChanged={vi.fn()}
      />,
    );
    expect(describeViolations(await scan(container))).toBe('');
    cleanup();

    const populated = render(
      <Exclusions
        owner={{ level: 'grant', grantId: GRANT.id }}
        exclusions={[
          {
            id: '55555555-5555-5555-5555-555555555555',
            kind: 'domain',
            value: 'legacy.acme.com',
            created_at: '2026-08-12T10:00:00Z',
          },
        ]}
        onChanged={vi.fn()}
      />,
    );
    expect(describeViolations(await scan(populated.container))).toBe('');
  }, 30_000);

  it('the instrument panel has no violations', async () => {
    // New at T039, and the only interactive control that lives in the shell rather than on
    // a page — so no surface above renders it. A fieldset whose legend went missing, or a
    // radio that lost its label, would be invisible to every other test here.
    const { container } = render(<InstrumentPanel />);
    const results = await scan(container);
    expect(describeViolations(results)).toBe('');
  }, 20_000);

  it('the account menu has no violations, open or closed', async () => {
    // Scanned in both states because they are different documents: closed, the whole panel
    // is unmounted and the surface is one icon-only button, which is the pattern that most
    // often ships with no accessible name at all. Open, it is a disclosure holding two
    // fieldsets — `aria-expanded`, `aria-controls` and the id they point at have to agree,
    // and a dangling `aria-controls` is invisible to every behavioural test in the suite.
    const user = userEvent.setup();
    const { container } = render(<AccountMenu signOut={vi.fn().mockResolvedValue(undefined)} />);

    expect(describeViolations(await scan(container))).toBe('');

    await user.click(screen.getByRole('button', { name: /^menu$/i }));
    await screen.findByRole('group', { name: /appearance/i });

    expect(describeViolations(await scan(container))).toBe('');
  }, 30_000);
});

describe('the presentation does not change the markup (R10)', () => {
  it.each(SURFACES)(
    '$name renders identically in all four presentations',
    async ({ mount, settle }) => {
      // The direct form of R10: appearance and density are resolved by the cascade, so a
      // component may not branch on either in JavaScript. The way that rule breaks is a
      // `density === 'compact' ? <TightRow/> : <Row/>` that passes every test rendering only
      // the default — and it would change the markup here.
      //
      // Compared as HTML rather than by a re-scan, because this is the assertion that
      // actually carries signal in jsdom: identical markup in all four presentations is the
      // property, and it is one a stylesheet cannot fake.
      const rendered: string[] = [];

      for (const { appearance, density } of PRESENTATIONS) {
        present(appearance, density);
        const { container } = mount();
        await settle();
        rendered.push(container.innerHTML);
        cleanup();
      }

      const [first, ...rest] = rendered;
      for (const html of rest) expect(html).toBe(first);
    },
    30_000,
  );
});

function unnamedControls(container: HTMLElement): string[] {
  const controls = [...container.querySelectorAll<HTMLElement>('input, select, textarea')].filter(
    (el) =>
      // A control that is not in the accessibility tree cannot carry an accessible name,
      // and does not need one: this assertion is about the controls a user can actually
      // reach. `type="hidden"` was the only such mechanism when this was written; the
      // username field the password form carries for credential managers (see
      // `settings/Settings.tsx`) is `type="text"` hidden by attribute instead, because
      // Chrome does not accept `type="hidden"` as a username. Same rule, wider net —
      // every control that *is* exposed is still held to the same requirement.
      el.getAttribute('type') !== 'hidden' &&
      !el.hasAttribute('hidden') &&
      el.getAttribute('aria-hidden') !== 'true',
  );

  return controls
    .filter((el) => {
      const id = el.getAttribute('id');
      const labelled =
        (id !== null && container.querySelector(`label[for="${id}"]`) !== null) ||
        el.getAttribute('aria-label') !== null ||
        el.getAttribute('aria-labelledby') !== null ||
        el.closest('label') !== null;
      return !labelled;
    })
    .map((el) => el.outerHTML);
}

describe('form controls carry accessible names', () => {
  it.each(SURFACES)('$name labels every input, select and textarea', async ({ mount, settle }) => {
    const { container } = mount();
    await settle();

    expect(unnamedControls(container)).toEqual([]);
  });

  it.each(PRESENTATIONS)(
    'every surface still labels its controls in $appearance / $density',
    async ({ appearance, density }) => {
      present(appearance, density);

      for (const { name, mount, settle } of SURFACES) {
        const { container } = mount();
        await settle();

        expect({ surface: name, unnamed: unnamedControls(container) }).toEqual({
          surface: name,
          unnamed: [],
        });
        cleanup();
      }
    },
    30_000,
  );

  it('the instrument panel labels both of its axes and every stop', () => {
    // A `<legend>` names the group; the `<label>` around each radio names the stop. Neither
    // is decoration — without them the panel is five unlabelled radios in a masthead.
    render(<InstrumentPanel />);

    expect(screen.getByRole('group', { name: /appearance/i })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: /density/i })).toBeInTheDocument();
    for (const name of [/^light$/i, /^dark$/i, /^system$/i, /^comfortable$/i, /^compact$/i]) {
      expect(screen.getByRole('radio', { name })).toBeInTheDocument();
    }
  });
});

describe('keyboard navigation', () => {
  it.each(PRESENTATIONS)(
    'reaches every sign-in control with Tab alone in $appearance / $density',
    async ({ appearance, density }) => {
      // Tab order is the property most likely to be lost by a density implementation that
      // reorders or re-wraps markup instead of re-pointing custom properties.
      present(appearance, density);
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
    },
  );

  it.each([
    ['appearance', /^light$/i, /^dark$/i],
    ['density', /^comfortable$/i, /^compact$/i],
  ] as const)('changing %s does not move focus off the control', async (_axis, from, to) => {
    // T039's binding constraint. The obvious implementation — re-mounting the tree, or
    // keying a wrapper on the appearance so React discards and recreates it — drops focus
    // to `<body>` mid-interaction, which on a keyboard is losing your place in the page.
    //
    // Driven by the arrow key rather than by a click, because that is the interaction the
    // failure actually breaks: a pointer user can look at the screen and click again.
    const user = userEvent.setup();
    render(<InstrumentPanel />);

    const start = screen.getByRole('radio', { name: from });
    start.focus();
    await user.keyboard('{ArrowRight}');

    const moved = screen.getByRole('radio', { name: to });
    expect(moved).toBeChecked();
    expect(moved).toHaveFocus();
    expect(document.activeElement).not.toBe(document.body);
  });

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
      <ConfirmDelete
        subject="Acme Corp Engagement"
        noun="project"
        reversibleAlternative="archive"
        onConfirm={onConfirm}
        onCancel={vi.fn()}
      />,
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
      <ConfirmDelete
        subject="Acme Corp Engagement"
        noun="project"
        reversibleAlternative="archive"
        onConfirm={vi.fn()}
        onCancel={vi.fn()}
      />,
    );

    const field = screen.getByLabelText(/type .* to confirm/i);
    const hintId = field.getAttribute('aria-describedby');
    expect(hintId).not.toBeNull();

    const hint = document.getElementById(hintId as string);
    expect(hint?.textContent).toMatch(/must match exactly/i);

    await user.click(field);
    await user.keyboard('Acme Corp Engagement');
    // "That matches." since T114 — the dialog now confirms targets as well as projects,
    // and its hint stopped saying "name" because a target's subject is a value. The claim
    // this test makes is that the hint is wired through `aria-describedby` and *changes*
    // when the typed text matches; the wording is incidental to it.
    expect(hint?.textContent).toMatch(/that matches/i);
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

/* ------------------------------------------------------------------ *
 * T040 — the focus ring, in both appearances.
 *
 * `global.css` carried a comment naming this task as the one that makes its claim true, so
 * this is where the claim is either kept or dropped.
 *
 * Asserted over the **authored stylesheets** rather than through the DOM, for the reason
 * this file's header gives: jsdom resolves no styles, so `getComputedStyle` on a focused
 * button returns nothing to check. Reading the CSS is the only way to make a statement
 * about a focus ring in this environment, and it is a stronger one than a spot check —
 * it covers every rule in the codebase rather than the handful a test remembered to focus.
 *
 * Three properties, each closing a different way the ring gets lost:
 *
 * 1. Every `:focus-visible` rule draws with `var(--border-focus)`. A hard-coded colour
 *    would be right in one appearance and wrong in the other, and `check-direction`'s
 *    literal-colour rule already forbids the spelling — this covers the token being
 *    swapped for a *different* token, which that check would allow.
 * 2. Nothing suppresses an outline without replacing it. `outline: none` is how a focus
 *    ring disappears for keyboard users while every visual review still passes.
 * 3. `--border-focus` is defined in both palettes, so neither appearance can resolve the
 *    ring to nothing. Its *contrast* against each surface is measured in
 *    `contrast.test.ts`; this asserts it exists to be measured.
 * ------------------------------------------------------------------ */

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '../src');

function stylesheetsUnder(directory: string): string[] {
  const found: string[] = [];
  for (const entry of readdirSync(directory)) {
    const full = join(directory, entry);
    if (statSync(full).isDirectory()) found.push(...stylesheetsUnder(full));
    else if (entry.endsWith('.css')) found.push(full);
  }
  return found;
}

/** Comments blanked, not removed, so a prose mention of `outline: none` is not a finding. */
function withoutComments(css: string): string {
  return css.replace(/\/\*[\s\S]*?\*\//g, (block) => block.replace(/[^\n]/g, ' '));
}

interface Rule {
  file: string;
  selector: string;
  body: string;
}

function rulesIn(file: string): Rule[] {
  const css = withoutComments(readFileSync(file, 'utf8'));
  const rules: Rule[] = [];
  // Flat declaration blocks only, which is every rule in this codebase — there is no
  // nesting and the two `@media` blocks contain ordinary rules this still matches.
  const pattern = /([^{}]+)\{([^{}]*)\}/g;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(css)) !== null) {
    // Both groups are non-optional in the pattern, so a match always has both. Spelled out
    // rather than asserted with `!`, which the lint config forbids.
    const [, selector = '', body = ''] = match;
    rules.push({
      file: relative(SRC, file).split('\\').join('/'),
      selector: selector.trim(),
      body,
    });
  }
  return rules;
}

describe('the focus ring survives both appearances', () => {
  const ALL_RULES = stylesheetsUnder(SRC).sort().flatMap(rulesIn);

  it('scans a stylesheet set that is not empty', () => {
    // A walk that found nothing would report every rule below as clean over zero rules —
    // the vacuously-green failure this codebase has shipped twice.
    expect(ALL_RULES.length).toBeGreaterThan(100);
  });

  it('draws every focus-visible ring with --border-focus', () => {
    // Grouped by *selector*, not by rule. A component may legitimately split its focused
    // state across two rules — `Readout` expands its clipped value in one and draws the
    // ring in the next — and asserting per rule reported that as a missing ring. The
    // property is "this selector gets a ring somewhere", not "in this block".
    const bodiesBySelector = new Map<string, { file: string; body: string }>();

    for (const rule of ALL_RULES) {
      for (const part of rule.selector.split(',')) {
        const selector = part.trim();
        if (!selector.includes(':focus-visible')) continue;

        const key = `${rule.file}: ${selector}`;
        const seen = bodiesBySelector.get(key);
        bodiesBySelector.set(key, {
          file: rule.file,
          body: (seen?.body ?? '') + rule.body,
        });
      }
    }

    // Every focusable primitive owns a ring, per `contracts/component-states.md`, plus the
    // global fallback. Fewer than that means a component stopped declaring one.
    expect(bodiesBySelector.size).toBeGreaterThanOrEqual(8);

    const untokened = [...bodiesBySelector.entries()]
      .filter(([, { body }]) => !body.includes('var(--border-focus)'))
      .map(([key]) => key);

    expect(untokened).toEqual([]);
  });

  it('never removes an outline without drawing a replacement', () => {
    const suppressed = ALL_RULES.filter(
      (rule) =>
        /outline\s*:\s*(none|0)\b/.test(rule.body) && !rule.body.includes('var(--border-focus)'),
    ).map((rule) => `${rule.file}: ${rule.selector}`);

    expect(suppressed).toEqual([]);
  });

  it('defines --border-focus in both palettes', () => {
    const tokens = withoutComments(readFileSync(join(SRC, 'styles/tokens.css'), 'utf8'));

    // The light block, the explicit dark block, and the `prefers-color-scheme` block a
    // `system` choice falls through to. All three must carry the token, or a focus ring
    // resolves to nothing for whoever lands in the one that does not.
    const declarations = tokens.match(/--border-focus\s*:/g) ?? [];
    expect(declarations.length).toBeGreaterThanOrEqual(3);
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
    // Narrowed by T009. This used to also assert that no authored stylesheet
    // existed — the other half of why contrast was unmeasurable, and obsolete
    // since `src/styles/tokens.css` shipped. What survives is the half that is
    // about *this environment*: if the suite ever moves to a real browser, this
    // test fails and forces the disabled rule to be reopened rather than
    // inherited. The colours themselves are measured in `contrast.test.ts`.
    //
    // axe probes a canvas while deciding whether text is an icon ligature, and
    // jsdom prints an unimplemented-getContext trace for it. Stubbed to keep the
    // suite's output readable — the stub is itself evidence for the claim this
    // test makes, since a real renderer would have answered.
    const getContext = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);

    const { container } = at('/sign-in', <SignInPage />);
    const results = await axe.run(container, { runOnly: ['color-contrast'] });
    getContext.mockRestore();

    // Neither passing nor failing: axe cannot resolve colours without layout.
    expect(results.violations).toHaveLength(0);
    expect(results.passes).toHaveLength(0);
  }, 20_000);
});

describe('the second-factor screens (Spec 005 T059)', () => {
  it.each(SECOND_FACTOR_SURFACES)(
    '$name has no violations',
    async ({ mount, settle }) => {
      const { container } = mount();
      await settle();
      expect(describeViolations(await scan(container))).toBe('');
    },
    20_000,
  );

  it.each(PRESENTATIONS)(
    'every second-factor screen is clean in $appearance / $density',
    async ({ appearance, density }) => {
      present(appearance, density);
      for (const { name, mount, settle } of SECOND_FACTOR_SURFACES) {
        const { container } = mount();
        await settle();
        expect(`${name}: ${describeViolations(await scan(container))}`).toBe(`${name}: `);
        cleanup();
      }
    },
    60_000,
  );

  it.each(SECOND_FACTOR_SURFACES)(
    '$name has exactly one level-1 heading',
    async ({ mount, settle }) => {
      mount();
      await settle();
      expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    },
  );

  it.each(SECOND_FACTOR_SURFACES)('$name labels every input', async ({ mount, settle }) => {
    const { container } = mount();
    await settle();
    for (const control of container.querySelectorAll<HTMLInputElement>('input, select, textarea')) {
      expect(control.getAttribute('aria-label') ?? control.labels?.[0]?.textContent ?? '').not.toBe(
        '',
      );
    }
  });
});
