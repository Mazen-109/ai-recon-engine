/**
 * T093 — the authorization-grant screens (US4).
 *
 * **Four properties, and each has a way of passing while broken.**
 *
 * *The form asks for the three fields that make a grant a grant.* A form that submitted
 * without a scope, an artifact or an expiry would be a form for recording an attestation
 * with extra decoration — the exact thing constitution v1.1.0 amended the product away
 * from. Asserted as "submit stays disabled", one field at a time, because a form that
 * disables submit until *everything* is filled passes an assertion that only checks the
 * complete case.
 *
 * *The two scope fields are told apart.* There are two controls on that form with "scope"
 * in the label and only one of them authorizes anything. A user who fills in the statement
 * and submits is refused for a field they believe they completed, so the enforced one is
 * asserted for being the one that is sent.
 *
 * *An address target is offered a grant, not a failed verification.* T092a. The backend
 * refuses an ownership challenge for an address with `verification_not_applicable`, and a
 * screen that drew that as a failure would report working software as broken. The
 * assertion is that the affordance is present **and** that no verify button is.
 *
 * *Refusals keep their names.* `outside_grant_scope` is the sentence explaining why a
 * program the tenant genuinely holds does not cover this asset; collapsed into "that
 * failed", it leaves the user with nothing to act on.
 */

import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../src/services/api';
import { AttachGrant } from '../src/pages/targets/AttachGrant';
import { GrantDetailPanel } from '../src/pages/grants/GrantDetail';
import { GrantList } from '../src/pages/grants/GrantList';
import { GrantsPage } from '../src/pages/grants/Grants';
import { RecordGrant } from '../src/pages/grants/RecordGrant';
import * as grantsApi from '../src/services/grants';
import * as targetsApi from '../src/services/targets';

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

vi.mock('../src/services/targets', async () => {
  const actual = await vi.importActual<typeof targetsApi>('../src/services/targets');
  return { ...actual, fetchTarget: vi.fn() };
});

const mocked = grantsApi as unknown as {
  listGrants: ReturnType<typeof vi.fn>;
  fetchGrant: ReturnType<typeof vi.fn>;
  recordGrant: ReturnType<typeof vi.fn>;
  revokeGrant: ReturnType<typeof vi.fn>;
  attachGrant: ReturnType<typeof vi.fn>;
  detachGrant: ReturnType<typeof vi.fn>;
};

const mockedTargets = targetsApi as unknown as { fetchTarget: ReturnType<typeof vi.fn> };

const GRANT_ID = '11111111-1111-1111-1111-111111111111';
const PROJECT_ID = '44444444-4444-4444-4444-444444444444';
const TARGET_ID = '77777777-7777-7777-7777-777777777777';

function grant(overrides: Partial<grantsApi.Grant> = {}): grantsApi.Grant {
  return {
    id: GRANT_ID,
    kind: 'bounty_program',
    name: 'Acme Public Bug Bounty',
    evidence: { kind: 'url', ref: 'https://acme.example/security/bounty' },
    scope_statement: 'Everything under acme, plus the published netblock.',
    effective_from: '2026-08-01T00:00:00Z',
    expires_at: '2026-11-01T00:00:00Z',
    revoked_at: null,
    state: 'live',
    scope_count: 2,
    attached_target_count: 0,
    ...overrides,
  };
}

function grantDetail(overrides: Partial<grantsApi.GrantDetail> = {}): grantsApi.GrantDetail {
  return {
    ...grant(),
    scope: [
      { id: '22222222-2222-2222-2222-222222222222', kind: 'domain', value: 'acme-fixture.com' },
      { id: '33333333-3333-3333-3333-333333333333', kind: 'range', value: '1.1.1.0/24' },
    ],
    exclusions: [],
    ...overrides,
  };
}

function target(overrides: Partial<targetsApi.TargetDetail> = {}): targetsApi.TargetDetail {
  return {
    id: TARGET_ID,
    project_id: PROJECT_ID,
    kind: 'address',
    value: '1.0.0.1',
    status: 'unverified',
    authorization_basis: null,
    scan_eligible: false,
    exclusion_count: 0,
    labels: [],
    version: 1,
    created_at: '2026-08-11T10:00:00Z',
    updated_at: '2026-08-11T10:00:00Z',
    raw_value: '1.0.0.1',
    note: null,
    attestation: {
      attested_by: { id: '99999999-9999-9999-9999-999999999999' },
      attested_at: '2026-08-11T10:00:00Z',
      statement_text: 'I confirm that I am authorized to test this fixture target.',
      statement_version: '2026-08-09',
    },
    verification: null,
    exclusions: [],
    ...overrides,
  };
}

function refusal(rule: string, detail = 'Refused.'): ApiError {
  return new ApiError(400, {
    type: 'https://recon.local/problems/validation_error',
    title: 'Validation Error',
    status: 400,
    detail,
    rule,
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.listGrants.mockResolvedValue({ items: [], next_cursor: null });
  mocked.fetchGrant.mockResolvedValue(grantDetail());
  mocked.recordGrant.mockResolvedValue(grant());
  mocked.revokeGrant.mockResolvedValue(grant({ state: 'revoked', revoked_at: '2026-08-12T10:00:00Z' }));
  mocked.attachGrant.mockResolvedValue({});
  mocked.detachGrant.mockResolvedValue({});
  mockedTargets.fetchTarget.mockResolvedValue(target());
});

/** Fill everything the form needs, so a test can then remove exactly one thing. */
async function fillTheForm(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.type(screen.getByLabelText(/^name$/i), 'Acme Public Bug Bounty');
  await user.type(screen.getByLabelText(/in scope/i), 'acme-fixture.com\n1.1.1.0/24');
  await user.type(screen.getByLabelText(/link to the authorization/i), 'https://acme.example/bounty');
  await user.type(screen.getByLabelText(/^expires$/i), '2026-11-01');
}

describe('recording a grant', () => {
  // Each field is removed from an otherwise complete form. Adding fields one by one with the
  // expiry last only ever proves the expiry: every earlier step is disabled by the fields
  // still missing, so a form that ignored the artifact passed that version unchanged.
  it.each([
    ['a name', /^name$/i],
    ['a scope', /in scope/i],
    ['an artifact', /link to the authorization/i],
    ['an expiry', /^expires$/i],
  ])('will not submit without %s', async (_field, label) => {
    const user = userEvent.setup();
    render(<RecordGrant />);
    const submit = screen.getByRole('button', { name: /record authorization/i });

    await fillTheForm(user);
    expect(submit).toBeEnabled();

    await user.clear(screen.getByLabelText(label));
    expect(submit).toBeDisabled();
  });

  it('sends the entered lines as scope, not the published statement', async () => {
    const user = userEvent.setup();
    render(<RecordGrant />);

    await fillTheForm(user);
    await user.type(
      screen.getByLabelText(/scope as published/i),
      'All acme properties are in scope.',
    );
    await user.click(screen.getByRole('button', { name: /record authorization/i }));

    await waitFor(() => {
      expect(mocked.recordGrant).toHaveBeenCalled();
    });
    const sent = mocked.recordGrant.mock.calls[0]?.[0] as grantsApi.RecordGrantInput;
    expect(sent.scope).toEqual(['acme-fixture.com', '1.1.1.0/24']);
    expect(sent.scopeStatement).toBe('All acme properties are in scope.');
  });

  it('drops blank lines rather than sending them', async () => {
    const user = userEvent.setup();
    render(<RecordGrant />);

    await user.type(screen.getByLabelText(/^name$/i), 'Acme');
    await user.type(screen.getByLabelText(/in scope/i), 'acme-fixture.com\n\n  \n1.1.1.0/24\n');
    await user.type(screen.getByLabelText(/link to the authorization/i), 'https://acme.example');
    await user.type(screen.getByLabelText(/^expires$/i), '2026-11-01');
    await user.click(screen.getByRole('button', { name: /record authorization/i }));

    await waitFor(() => {
      expect(mocked.recordGrant).toHaveBeenCalled();
    });
    const sent = mocked.recordGrant.mock.calls[0]?.[0] as grantsApi.RecordGrantInput;
    expect(sent.scope).toEqual(['acme-fixture.com', '1.1.1.0/24']);
  });

  it('says that recording is not attaching', async () => {
    const user = userEvent.setup();
    render(<RecordGrant />);

    await fillTheForm(user);
    await user.click(screen.getByRole('button', { name: /record authorization/i }));

    // FR-046's counterpart for this basis: a live grant sitting in the account authorizes
    // nothing until a target is attached to it, and a user who is not told that will
    // expect their inventory to have become scannable.
    expect(await screen.findByText(/does not make anything scannable/i)).toBeInTheDocument();
  });

  it.each([
    ['grant_evidence_missing', /nobody can check later/i],
    ['grant_scope_empty', /human context/i],
    ['grant_expiry_missing', /authorizes traffic forever/i],
    ['grant_window_invalid', /closes as it opens/i],
  ])('renders %s in its own words', async (rule, expected) => {
    const user = userEvent.setup();
    mocked.recordGrant.mockRejectedValue(refusal(rule));
    render(<RecordGrant />);

    await fillTheForm(user);
    await user.click(screen.getByRole('button', { name: /record authorization/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(expected);
  });

  it('reuses the target vocabulary for a scope entry in reserved space', async () => {
    // Scope entries are validated by exactly the rules a target is (FR-039), so a program
    // page naming the loopback earns the sentence that refuses it as a target. A second
    // copy of that table here would be the thing that drifts.
    const user = userEvent.setup();
    mocked.recordGrant.mockRejectedValue(refusal('address_loopback'));
    render(<RecordGrant />);

    await fillTheForm(user);
    await user.click(screen.getByRole('button', { name: /record authorization/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/points back at whatever asks/i);
  });
});

describe('the grant list', () => {
  it('asks for live grants first and says so', async () => {
    render(<GrantList onOpen={vi.fn()} />);

    await waitFor(() => {
      expect(mocked.listGrants).toHaveBeenCalledWith(
        expect.objectContaining({ state: 'live' }),
      );
    });
    expect(screen.getByText(/in force now/i)).toBeInTheDocument();
  });

  it('re-queries when the state filter changes', async () => {
    const user = userEvent.setup();
    render(<GrantList onOpen={vi.fn()} />);
    await screen.findByRole('radio', { name: 'live' });

    await user.click(screen.getByRole('radio', { name: 'revoked' }));

    await waitFor(() => {
      expect(mocked.listGrants).toHaveBeenCalledWith(
        expect.objectContaining({ state: 'revoked' }),
      );
    });
  });

  it('shows the state, the scope size and what stands on each grant', async () => {
    mocked.listGrants.mockResolvedValue({
      items: [grant({ attached_target_count: 3 })],
      next_cursor: null,
    });
    render(<GrantList onOpen={vi.fn()} />);

    const row = await screen.findByText('Acme Public Bug Bounty');
    expect(row).toBeInTheDocument();
    expect(screen.getByText('Live')).toBeInTheDocument();
    expect(screen.getByText('2 entries')).toBeInTheDocument();
    // The count is what makes revocation's cost visible before the action rather than in
    // the response to it.
    expect(screen.getByText('3 attached')).toBeInTheDocument();
  });

  it('tells a tenant with nothing recorded what a grant is for', async () => {
    render(<GrantList onOpen={vi.fn()} />);

    expect(await screen.findByText(/No authorizations in force/i)).toBeInTheDocument();
    expect(screen.getByText(/assets you do not control/i)).toBeInTheDocument();
  });

  it('says a failed load is a failed load, not an empty account', async () => {
    // The two are opposite facts and only one of them is about the tenant. A list that
    // rendered its empty state on a network failure would tell a user with eleven live
    // engagements that they hold none.
    mocked.listGrants.mockRejectedValue(new Error('gone'));
    render(<GrantList onOpen={vi.fn()} />);

    expect(await screen.findByRole('alert')).toHaveTextContent(/could not be loaded/i);
    expect(screen.queryByText(/No authorizations in force/i)).not.toBeInTheDocument();
  });

  it('appends the next page rather than replacing what is on screen', async () => {
    const user = userEvent.setup();
    const second = grant({ id: '55555555-5555-5555-5555-555555555555', name: 'Northwind letter' });
    mocked.listGrants
      .mockResolvedValueOnce({ items: [grant()], next_cursor: 'page-2' })
      .mockResolvedValueOnce({ items: [second], next_cursor: null });
    render(<GrantList onOpen={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: /load more/i }));

    expect(await screen.findByText('Northwind letter')).toBeInTheDocument();
    // The rows already read are still true; a user three pages in does not get them
    // re-fetched under their scroll.
    expect(screen.getByText('Acme Public Bug Bounty')).toBeInTheDocument();
  });

  it('leaves the loaded rows alone when the next page fails', async () => {
    const user = userEvent.setup();
    mocked.listGrants
      .mockResolvedValueOnce({ items: [grant()], next_cursor: 'page-2' })
      .mockRejectedValueOnce(new Error('gone'));
    render(<GrantList onOpen={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: /load more/i }));

    expect(await screen.findByText(/already listed are unaffected/i)).toBeInTheDocument();
    expect(screen.getByText('Acme Public Bug Bounty')).toBeInTheDocument();
  });

  it('opens a grant from the row', async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    mocked.listGrants.mockResolvedValue({ items: [grant()], next_cursor: null });
    render(<GrantList onOpen={onOpen} />);

    await user.click(await screen.findByText('Acme Public Bug Bounty'));

    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: GRANT_ID }));
  });

  it('renders cards instead of a table at the narrow breakpoint (FR-020)', async () => {
    // jsdom implements no `matchMedia`, so every test above renders the wide presentation.
    // The card stack is the same rows in the shape a phone can carry, and it is driven by
    // the same `Column[]` array — so a field that exists in one and not the other is a
    // divergence this assertion catches.
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      configurable: true,
      value: vi.fn((query: string) => ({
        matches: true,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
        onchange: null,
      })),
    });
    mocked.listGrants.mockResolvedValue({ items: [grant()], next_cursor: null });
    render(<GrantList onOpen={vi.fn()} />);

    expect(
      await screen.findByRole('article', { name: /Acme Public Bug Bounty/i }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });
});

describe('the grant detail', () => {
  it('separates the enforced scope from the published statement', async () => {
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    const entries = await screen.findByRole('list', { name: 'Scope entries' });
    expect(within(entries).getByText('acme-fixture.com')).toBeInTheDocument();
    expect(within(entries).getByText('1.1.1.0/24')).toBeInTheDocument();
    // The statement is context, not enforcement, and the screen has to say which is which.
    expect(screen.getByText(/decide what may be attached/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Scope as published' })).toBeInTheDocument();
  });

  it('states what a revocation costs before performing one', async () => {
    const user = userEvent.setup();
    mocked.fetchGrant.mockResolvedValue(grantDetail({ attached_target_count: 4 }));
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: /revoke authorization/i }));

    const warning = await screen.findByRole('alert');
    expect(warning).toHaveTextContent(/4 attached targets/i);
    expect(warning).toHaveTextContent(/no grace period/i);
    // Nothing has happened yet — the first click is the confirmation, not the action.
    expect(mocked.revokeGrant).not.toHaveBeenCalled();
  });

  it('revokes on the second click and re-reads the grant', async () => {
    const user = userEvent.setup();
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: /revoke authorization/i }));
    mocked.fetchGrant.mockResolvedValue(
      grantDetail({ state: 'revoked', revoked_at: '2026-08-12T10:00:00Z' }),
    );
    await user.click(screen.getByRole('button', { name: /^revoke authorization$/i }));

    await waitFor(() => {
      expect(mocked.revokeGrant).toHaveBeenCalledWith(GRANT_ID);
    });
    expect(await screen.findByText('Revoked')).toBeInTheDocument();
  });

  it('lets a user back out of a revocation they opened', async () => {
    const user = userEvent.setup();
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: /revoke authorization/i }));
    await user.click(screen.getByRole('button', { name: /keep it/i }));

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(mocked.revokeGrant).not.toHaveBeenCalled();
  });

  it('reports a failed revocation rather than showing it as done', async () => {
    const user = userEvent.setup();
    mocked.revokeGrant.mockRejectedValue(refusal('grant_revoked'));
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    await user.click(await screen.findByRole('button', { name: /revoke authorization/i }));
    await user.click(screen.getByRole('button', { name: /^revoke authorization$/i }));

    expect(await screen.findByText(/has been revoked/i)).toBeInTheDocument();
  });

  it('says a failed load is a failed load', async () => {
    mocked.fetchGrant.mockRejectedValue(new Error('gone'));
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    expect(await screen.findByRole('alert')).toHaveTextContent(/could not be loaded/i);
  });

  it('names an absent statement rather than leaving the region blank', async () => {
    // A blank area under a heading reads as a screen that failed to load, which is the
    // failure this panel's siblings avoid by saying "none" in words.
    mocked.fetchGrant.mockResolvedValue(grantDetail({ scope_statement: null }));
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    expect(await screen.findByText(/None recorded/i)).toBeInTheDocument();
  });

  it('reports the revocation timestamp once there is one', async () => {
    mocked.fetchGrant.mockResolvedValue(
      grantDetail({ state: 'revoked', revoked_at: '2026-08-12T10:00:00Z' }),
    );
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    // The pill answers whether; this row answers when, and they must not be the same word.
    expect(await screen.findByText('Revoked at')).toBeInTheDocument();
    expect(screen.queryByText('Never.')).not.toBeInTheDocument();
  });

  it('lists a grant-level exclusion by value, not as a count (T103)', async () => {
    // The placeholder this replaces said "1 recorded." A number is not an out-of-scope
    // list: a user checking what a program excluded needs the names, and FR-043 exists so
    // that list lives here rather than transcribed onto every target the grant covers.
    mocked.fetchGrant.mockResolvedValue(
      grantDetail({
        exclusions: [
          {
            id: '9c2f4a52-08b1-4c62-9e70-2c9a3f5c1d44',
            kind: 'domain' as const,
            value: 'out-of-scope.acme.com',
            created_at: '2026-08-12T10:00:00Z',
          },
        ],
      }),
    );
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    expect(await screen.findByText('out-of-scope.acme.com')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /stop excluding out-of-scope\.acme\.com/i }),
    ).toBeInTheDocument();
  });

  it('offers no revocation for a grant already revoked', async () => {
    mocked.fetchGrant.mockResolvedValue(
      grantDetail({ state: 'revoked', revoked_at: '2026-08-12T10:00:00Z' }),
    );
    render(<GrantDetailPanel grantId={GRANT_ID} onClose={vi.fn()} />);

    await screen.findByText('Revoked');
    expect(screen.queryByRole('button', { name: /revoke authorization/i })).not.toBeInTheDocument();
  });
});

describe('attaching a grant to a target (T092a)', () => {
  it('offers a grant to an address target rather than a verification', async () => {
    mocked.listGrants.mockResolvedValue({ items: [grant()], next_cursor: null });
    render(<AttachGrant projectId={PROJECT_ID} target={target()} onChanged={vi.fn()} />);

    expect(await screen.findByLabelText(/attach an authorization/i)).toBeInTheDocument();
    expect(screen.getByText(/how an address or range becomes scannable/i)).toBeInTheDocument();
    // The whole point of T092a: this is not presented as a failed or missing proof.
    expect(screen.queryByRole('button', { name: /verify/i })).not.toBeInTheDocument();
  });

  it('attaches the chosen grant', async () => {
    const user = userEvent.setup();
    const onChanged = vi.fn();
    mocked.listGrants.mockResolvedValue({ items: [grant()], next_cursor: null });
    render(<AttachGrant projectId={PROJECT_ID} target={target()} onChanged={onChanged} />);

    await user.selectOptions(
      await screen.findByLabelText(/attach an authorization/i),
      GRANT_ID,
    );
    await user.click(screen.getByRole('button', { name: /attach authorization/i }));

    await waitFor(() => {
      // The target's version, not the grant's — see `services/grants.ts` (T114).
      expect(mocked.attachGrant).toHaveBeenCalledWith(PROJECT_ID, TARGET_ID, GRANT_ID, 1);
    });
    // Re-read from the server rather than patched locally: the status, the basis and the
    // eligibility all changed, and only the server knows what they became.
    expect(mockedTargets.fetchTarget).toHaveBeenCalledWith(PROJECT_ID, TARGET_ID);
    expect(onChanged).toHaveBeenCalled();
  });

  it('explains an out-of-scope refusal instead of restating it', async () => {
    const user = userEvent.setup();
    mocked.listGrants.mockResolvedValue({ items: [grant()], next_cursor: null });
    mocked.attachGrant.mockRejectedValue(refusal('outside_grant_scope'));
    render(<AttachGrant projectId={PROJECT_ID} target={target()} onChanged={vi.fn()} />);

    await user.selectOptions(
      await screen.findByLabelText(/attach an authorization/i),
      GRANT_ID,
    );
    await user.click(screen.getByRole('button', { name: /attach authorization/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /not inside the scope that grant declares/i,
    );
  });

  it('offers a way forward when the tenant holds no live grant', async () => {
    render(<AttachGrant projectId={PROJECT_ID} target={target()} onChanged={vi.fn()} />);

    expect(await screen.findByText(/no authorization that is in force/i)).toBeInTheDocument();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
  });

  it('offers detachment once a grant is the basis, and says what it costs', async () => {
    const user = userEvent.setup();
    const attached = target({
      status: 'authorized',
      scan_eligible: true,
      authorization_basis: {
        form: 'grant',
        grant_id: GRANT_ID,
        grant_name: 'Acme Public Bug Bounty',
        expires_at: '2026-11-01T00:00:00Z',
      },
    });
    render(<AttachGrant projectId={PROJECT_ID} target={attached} onChanged={vi.fn()} />);

    expect(await screen.findByText(/stops being scannable immediately/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /detach grant/i }));

    await waitFor(() => {
      expect(mocked.detachGrant).toHaveBeenCalledWith(PROJECT_ID, TARGET_ID, 1);
    });
  });
});

describe('a grant that lapsed while attached', () => {
  it('names it, says it authorizes nothing, and still offers to detach it', async () => {
    const user = userEvent.setup();
    const lapsed = target({
      status: 'authorized',
      lapsed_grant: {
        grant_id: GRANT_ID,
        grant_name: 'Acme Public Bug Bounty',
        state: 'revoked',
        expires_at: '2026-12-01T00:00:00Z',
        revoked_at: '2026-10-17T09:30:00Z',
      },
    });
    render(<AttachGrant projectId={PROJECT_ID} target={lapsed} onChanged={vi.fn()} />);

    expect(
      await screen.findByText(/Acme Public Bug Bounty is still attached, and was revoked 2026-10-17/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /detach grant/i }));

    await waitFor(() => {
      expect(mocked.detachGrant).toHaveBeenCalledWith(PROJECT_ID, TARGET_ID, 1);
    });
  });
});

describe('the authorizations page', () => {
  it('opens a grant from the list and closes it again', async () => {
    const user = userEvent.setup();
    mocked.listGrants.mockResolvedValue({ items: [grant()], next_cursor: null });
    render(<GrantsPage />);

    await user.click(await screen.findByText('Acme Public Bug Bounty'));
    expect(await screen.findByRole('list', { name: 'Scope entries' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Close' }));

    expect(screen.queryByRole('list', { name: 'Scope entries' })).not.toBeInTheDocument();
  });

  it('re-reads the list once a grant is recorded', async () => {
    const user = userEvent.setup();
    render(<GrantsPage />);
    await screen.findByLabelText(/in scope/i);
    const before = mocked.listGrants.mock.calls.length;

    await fillTheForm(user);
    await user.click(screen.getByRole('button', { name: /record authorization/i }));

    // The list does not poll, so a grant recorded above it would otherwise be absent from
    // the table directly beneath the notice announcing it.
    await waitFor(() => {
      expect(mocked.listGrants.mock.calls.length).toBeGreaterThan(before);
    });
  });

  it('re-reads the list once a grant is revoked', async () => {
    const user = userEvent.setup();
    mocked.listGrants.mockResolvedValue({ items: [grant()], next_cursor: null });
    render(<GrantsPage />);

    await user.click(await screen.findByText('Acme Public Bug Bounty'));
    await user.click(await screen.findByRole('button', { name: /revoke authorization/i }));
    const before = mocked.listGrants.mock.calls.length;
    await user.click(screen.getByRole('button', { name: /^revoke authorization$/i }));

    await waitFor(() => {
      expect(mocked.listGrants.mock.calls.length).toBeGreaterThan(before);
    });
  });
});

describe('the refusal vocabulary', () => {
  it('names every grant rule the endpoints can send', () => {
    // The counterpart of the assertion `targets.test.tsx` makes about its own table. A rule
    // the server can produce and this build has no sentence for falls through to the
    // server's own `detail`, which is better than a shrug and worse than a sentence.
    const contractRules = [
      'grant_evidence_missing',
      'grant_scope_empty',
      'grant_expiry_missing',
      'grant_window_invalid',
      'grant_expired',
      'grant_revoked',
      'outside_grant_scope',
    ];

    expect([...grantsApi.knownGrantRules].sort()).toEqual([...contractRules].sort());
  });

  it('falls through to the target vocabulary rather than shrugging', () => {
    expect(grantsApi.describeGrantRefusal(refusal('domain_public_suffix'))).toMatch(
      /nobody controls it/i,
    );
  });

  it('uses the server’s own sentence for a rule this build has never heard of', () => {
    expect(
      grantsApi.describeGrantRefusal(refusal('grant_something_new', 'The server said this.')),
    ).toBe('The server said this.');
  });
});
