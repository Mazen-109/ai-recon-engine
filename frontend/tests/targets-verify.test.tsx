/**
 * T076 — the verification screen (US3).
 *
 * Its own file rather than more of `target-list.test.tsx`, for the reason that file gives
 * about `targets.test.tsx`: these are different properties. The reading screens are about
 * what the controls ask the server for; this one is about a two-step flow whose halves can
 * each look right while the pair is wrong.
 *
 * **Three properties, and each has a way of passing while broken.**
 *
 * *The record is copyable.* A value the user must transcribe by hand is a value they will
 * get wrong, and the failure surfaces as `record_mismatch` — which reads as the product
 * being broken. So the assertion is that the exact string reaches the clipboard, and that a
 * clipboard the browser refuses to give us is *reported* rather than silently swallowed.
 *
 * *The four outcomes stay four sentences.* A screen that renders "verification failed" for
 * all of them passes any test that only checks something appeared. Each outcome is asserted
 * for the thing that distinguishes it — and `lookup_failed` specifically for **not** reading
 * as the user's mistake, since nothing about their record needs changing.
 *
 * *The challenge survives a failed check.* The token is disclosed exactly once, by the issue
 * response; a screen that cleared it on failure would leave the user unable to see what they
 * were supposed to publish, with reissuing as the only way back.
 */

import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../src/services/api';
import { TargetDetailPanel } from '../src/pages/targets/TargetDetail';
import { VerifyTargetPanel } from '../src/pages/targets/VerifyTarget';
import * as grantsApi from '../src/services/grants';
import * as targetsApi from '../src/services/targets';

// Spec 004 T078 — the target panel now holds the scan history, which reads its own list.
vi.mock('../src/services/scans', async () => {
  const actual = await vi.importActual<typeof import('../src/services/scans')>(
    '../src/services/scans',
  );
  return { ...actual, listScans: vi.fn().mockResolvedValue({ items: [], next_cursor: null }) };
});

vi.mock('../src/services/targets', async () => {
  const actual = await vi.importActual<typeof targetsApi>('../src/services/targets');
  return {
    ...actual,
    issueChallenge: vi.fn(),
    checkVerification: vi.fn(),
    fetchTarget: vi.fn(),
  };
});

/**
 * Mocked here because the detail panel grew an `AttachGrant` block at T092a and now reads
 * the organization's live grants on mount. Unmocked, that call goes to the real `api` and
 * the panel renders its loading line while every assertion below still passes — a fetch
 * nothing waited for, in a file that is not about grants.
 */
vi.mock('../src/services/grants', async () => {
  const actual = await vi.importActual<typeof grantsApi>('../src/services/grants');
  return { ...actual, listGrants: vi.fn(), attachGrant: vi.fn(), detachGrant: vi.fn() };
});

const mocked = targetsApi as unknown as {
  issueChallenge: ReturnType<typeof vi.fn>;
  checkVerification: ReturnType<typeof vi.fn>;
  fetchTarget: ReturnType<typeof vi.fn>;
};

const mockedGrants = grantsApi as unknown as {
  listGrants: ReturnType<typeof vi.fn>;
  attachGrant: ReturnType<typeof vi.fn>;
  detachGrant: ReturnType<typeof vi.fn>;
};

const PROJECT_ID = '44444444-4444-4444-4444-444444444444';
const TARGET_ID = '77777777-7777-7777-7777-777777777777';
const VALUE = 'app.example-fixture.com';

/**
 * A token-shaped string, so an assertion about transcription is about a realistic value.
 *
 * **Do not regenerate it.** Its entropy is high enough that gitleaks reads it as a
 * credential — the first CI run after this file landed failed on exactly that — so the
 * literal is allowlisted by value in `.gitleaks.toml`. A new value would fail the scan
 * again under a new fingerprint. The scanner is not wrong to look; this string has simply
 * never authorized anything, and real challenge tokens are minted per challenge and
 * disclosed once, in a response.
 */
const TOKEN = 'yq7Xr2N4pLd8sVb1KcT6mZ0aJ3wE5hG9uY-fRqOiPxs';
const EXPECTED_RECORD = `recon-verify=${TOKEN}`;

function challenge(overrides: Partial<targetsApi.Challenge> = {}): targetsApi.Challenge {
  return {
    id: '88888888-8888-8888-8888-888888888888',
    method: 'dns_txt',
    expected_record: EXPECTED_RECORD,
    record_name: `_recon-verify.${VALUE}`,
    expires_at: '2026-08-19T10:00:00Z',
    ...overrides,
  };
}

function result(
  outcome: targetsApi.VerificationOutcome,
  overrides: Partial<targetsApi.VerificationResult> = {},
): targetsApi.VerificationResult {
  return {
    method: 'dns_txt',
    outcome,
    observed_evidence: null,
    attempted_at: '2026-08-12T10:00:00Z',
    target_status: outcome === 'succeeded' ? 'verified' : 'verification_failed',
    ...overrides,
  };
}

function detail(
  overrides: Partial<targetsApi.TargetDetail> = {},
): targetsApi.TargetDetail {
  return {
    id: TARGET_ID,
    project_id: PROJECT_ID,
    kind: 'domain',
    value: VALUE,
    status: 'unverified',
    authorization_basis: null,
    scan_eligible: false,
    exclusion_count: 0,
    labels: [],
    version: 1,
    created_at: '2026-08-11T10:00:00Z',
    updated_at: '2026-08-11T10:00:00Z',
    raw_value: VALUE,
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

function mount(onVerified?: () => void) {
  return render(
    <VerifyTargetPanel
      projectId={PROJECT_ID}
      targetId={TARGET_ID}
      targetValue={VALUE}
      onClose={vi.fn()}
      {...(onVerified ? { onVerified } : {})}
    />,
  );
}

/** Take the panel to the point where a record is on screen. */
async function issued(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.click(screen.getByRole('button', { name: /get the record to publish/i }));
  await screen.findByDisplayValue(EXPECTED_RECORD);
}

/**
 * Replace `navigator.clipboard`, **after** `userEvent.setup()` and never before.
 *
 * jsdom ships no clipboard, and user-event installs its own stub as part of `setup()` — so
 * a definition written in `beforeEach` is silently replaced by the time a click lands, and
 * every assertion about what was copied is an assertion about a spy nothing calls. That is
 * the shape of failure worth a helper: it does not error, it just never records.
 */
function stubClipboard(writeText: ReturnType<typeof vi.fn>): ReturnType<typeof vi.fn> {
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText },
    configurable: true,
    writable: true,
  });
  return writeText;
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.issueChallenge.mockResolvedValue(challenge());
  mocked.fetchTarget.mockResolvedValue(detail());
  mockedGrants.listGrants.mockResolvedValue({ items: [], next_cursor: null });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe('choosing a method', () => {
  it('preselects DNS TXT and says what the other one costs', async () => {
    // FR-021 offers both, and the constitution requires both to exist. The default is the
    // one that makes no outbound request to a host the user nominated (research R6) — and
    // the difference is stated, because a default that is silently safer teaches nothing.
    mount();

    expect(screen.getByRole('radio', { name: /dns txt record/i })).toBeChecked();
    expect(screen.getByRole('radio', { name: /file served over http/i })).not.toBeChecked();

    const user = userEvent.setup();
    await user.click(screen.getByRole('radio', { name: /file served over http/i }));

    expect(screen.getByText(/asks our servers to make a request to your host/i)).toBeVisible();
    expect(screen.getByText(/redirects are refused/i)).toBeVisible();
  });

  it('asks for the method the user chose', async () => {
    const user = userEvent.setup();
    mount();

    await user.click(screen.getByRole('radio', { name: /file served over http/i }));
    await user.click(screen.getByRole('button', { name: /get the record to publish/i }));

    await waitFor(() => {
      expect(mocked.issueChallenge).toHaveBeenCalledWith(PROJECT_ID, TARGET_ID, 'http_file');
    });
  });

  it('names the file path rather than a record name for the HTTP method', async () => {
    // The two methods publish to different places, and a screen that said "record name"
    // over a URL path would be instructing the user to create a DNS entry.
    mocked.issueChallenge.mockResolvedValue(
      challenge({ method: 'http_file', record_name: '/.well-known/recon-verify.txt' }),
    );
    const user = userEvent.setup();
    mount();

    await user.click(screen.getByRole('radio', { name: /file served over http/i }));
    await issued(user);

    expect(screen.getByLabelText('File path')).toHaveValue('/.well-known/recon-verify.txt');
    expect(screen.getByLabelText('File contents')).toHaveValue(EXPECTED_RECORD);
    expect(screen.queryByLabelText('Record name')).toBeNull();
  });
});

describe('the record is copyable', () => {
  it('puts the exact record on the clipboard', async () => {
    const user = userEvent.setup();
    const writeText = stubClipboard(vi.fn().mockResolvedValue(undefined));
    mount();
    await issued(user);

    await user.click(screen.getByRole('button', { name: /copy record value/i }));

    expect(writeText).toHaveBeenCalledWith(EXPECTED_RECORD);
    expect(await screen.findByText('Copied.')).toBeVisible();
  });

  it('copies the record name separately from its value', async () => {
    // Two fields, because they go to two boxes in a DNS console. One combined string would
    // have to be split by hand, which is the transcription error this exists to prevent.
    const user = userEvent.setup();
    const writeText = stubClipboard(vi.fn().mockResolvedValue(undefined));
    mount();
    await issued(user);

    await user.click(screen.getByRole('button', { name: /copy record name/i }));

    expect(writeText).toHaveBeenCalledWith(`_recon-verify.${VALUE}`);
  });

  it('says so when the clipboard is unavailable rather than doing nothing', async () => {
    // `navigator.clipboard` is absent over plain HTTP and blocked by permission policy in
    // some embeds. A copy button that fails silently is worse than no button: the user
    // walks away believing they hold the value.
    const user = userEvent.setup();
    stubClipboard(vi.fn().mockRejectedValue(new Error('denied')));
    mount();
    await issued(user);

    await user.click(screen.getByRole('button', { name: /copy record value/i }));

    expect(await screen.findByText(/could not copy automatically/i)).toBeVisible();
  });

  it('leaves the value selectable when copying is not an option', async () => {
    // The fallback the message above points at. A `<code>` block would have nothing to
    // select on focus; a readonly input does, which is why it is an input.
    const user = userEvent.setup();
    mount();
    await issued(user);

    const field = screen.getByLabelText('Record value');
    expect(field).toHaveAttribute('readonly');
    await user.click(field);
    expect(field).toHaveFocus();
  });
});

describe('the four outcomes stay four sentences', () => {
  it.each([
    ['record_absent', /not found/i],
    ['record_mismatch', /does not carry this challenge/i],
    ['lookup_failed', /could not be completed/i],
    ['refused_rate_limit', /too many checks/i],
  ] as const)('%s says specifically what happened', async (outcome, matcher) => {
    mocked.checkVerification.mockResolvedValue(result(outcome));
    const user = userEvent.setup();
    mount();
    await issued(user);

    await user.click(screen.getByRole('button', { name: /check now/i }));

    expect(await screen.findByText(matcher)).toBeVisible();
  });

  it('does not blame the user for a lookup that failed on our side', async () => {
    // The distinction the backend keeps four outcomes for. `record_absent` means "publish
    // it"; `lookup_failed` means the check could not run. Telling the second user to fix
    // their record sends them to re-check something already correct.
    mocked.checkVerification.mockResolvedValue(result('lookup_failed'));
    const user = userEvent.setup();
    mount();
    await issued(user);

    await user.click(screen.getByRole('button', { name: /check now/i }));

    const message = await screen.findByText(/could not be completed/i);
    expect(message).toHaveTextContent(/nothing needs changing/i);
  });

  it('shows what was found when the server recorded evidence', async () => {
    mocked.checkVerification.mockResolvedValue(
      result('record_mismatch', { observed_evidence: 'recon-verify=an-older-challenge' }),
    );
    const user = userEvent.setup();
    mount();
    await issued(user);

    await user.click(screen.getByRole('button', { name: /check now/i }));

    expect(await screen.findByText('recon-verify=an-older-challenge')).toBeVisible();
  });

  it('reports success and tells the surrounding screen', async () => {
    const onVerified = vi.fn();
    mocked.checkVerification.mockResolvedValue(result('succeeded'));
    const user = userEvent.setup();
    mount(onVerified);
    await issued(user);

    await user.click(screen.getByRole('button', { name: /check now/i }));

    expect(await screen.findByText(/verified\./i)).toBeVisible();
    expect(onVerified).toHaveBeenCalledTimes(1);
    // Disabled afterwards: the challenge is spent, and a second check would answer 404 on
    // a screen that has just said the opposite.
    expect(screen.getByRole('button', { name: /check now/i })).toBeDisabled();
  });
});

describe('the challenge survives a failed check', () => {
  it('keeps the record on screen so the user can publish it and retry', async () => {
    // The token is disclosed once, by the issue response — `GET /targets/{id}` does not
    // return it. A screen that cleared it on failure would leave the user unable to see
    // what they were meant to publish, with reissuing as the only way back.
    mocked.checkVerification.mockResolvedValue(result('record_absent'));
    const user = userEvent.setup();
    mount();
    await issued(user);

    await user.click(screen.getByRole('button', { name: /check now/i }));
    await screen.findByText(/not found/i);

    expect(screen.getByLabelText('Record value')).toHaveValue(EXPECTED_RECORD);
    expect(mocked.issueChallenge).toHaveBeenCalledTimes(1);
  });

  it('reports a refused issue without leaving the screen blank', async () => {
    mocked.issueChallenge.mockRejectedValue(
      new ApiError(409, {
        type: 'about:blank',
        title: 'Conflict',
        status: 409,
        detail: 'A verification challenge is already live for this target.',
        rule: 'challenge_already_live',
      }),
    );
    const user = userEvent.setup();
    mount();

    await user.click(screen.getByRole('button', { name: /get the record to publish/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/already live/i);
    // Still offering the way forward, rather than an error where the control used to be.
    expect(screen.getByRole('button', { name: /get the record to publish/i })).toBeVisible();
  });
});

describe('the way in', () => {
  it('is offered on a domain target and not on an address one', async () => {
    // FR-026 is explicit that an address is never *offered* an ownership challenge. A
    // button that answered `409 verification_not_applicable` would be the same failure as
    // showing such a target as failing verification.
    const onVerify = vi.fn();
    mocked.fetchTarget.mockResolvedValue(detail());
    const { rerender } = render(
      <TargetDetailPanel
        projectId={PROJECT_ID}
        targetId={TARGET_ID}
        onClose={vi.fn()}
        onVerify={onVerify}
      />, { wrapper: MemoryRouter });

    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /verify ownership/i }));
    expect(onVerify).toHaveBeenCalledTimes(1);

    mocked.fetchTarget.mockResolvedValue(
      detail({ kind: 'address', value: '198.18.0.10', raw_value: '198.18.0.10' }),
    );
    // A different `targetId`, because the panel re-fetches on that prop and re-rendering
    // with the same one would leave the first target's markup on screen — the assertion
    // below would then be about a domain that never changed.
    rerender(
      <TargetDetailPanel
        projectId={PROJECT_ID}
        targetId="55555555-5555-5555-5555-555555555555"
        onClose={vi.fn()}
        onVerify={onVerify}
      />, { wrapper: MemoryRouter });

    await screen.findByText(/not applicable/i);
    expect(screen.queryByRole('button', { name: /verify ownership/i })).toBeNull();
    expect(screen.getByText(/reaches scan-eligibility through an authorization grant/i))
      .toBeVisible();
  });

  it('names the grant that authorizes a target, and when it ends (T092, FR-044)', async () => {
    // "Is this scannable" and "on whose authority" are different questions with different
    // consequences, and a screen that answers only the first leaves a reviewer unable to
    // see which of their assets stand on somebody else's engagement.
    mocked.fetchTarget.mockResolvedValue(
      detail({
        kind: 'address',
        value: '198.18.0.10',
        raw_value: '198.18.0.10',
        status: 'authorized',
        scan_eligible: true,
        authorization_basis: {
          form: 'grant',
          grant_id: '11111111-1111-1111-1111-111111111111',
          grant_name: 'Acme Public Bug Bounty',
          expires_at: '2026-11-01T00:00:00Z',
        },
      }),
    );
    render(<TargetDetailPanel projectId={PROJECT_ID} targetId={TARGET_ID} onClose={vi.fn()} />, { wrapper: MemoryRouter });

    expect(await screen.findByText('Acme Public Bug Bounty')).toBeVisible();
    expect(screen.getByText(/Grant\. Expires/i)).toBeVisible();
  });

  it('says that an affirmed claim is not an authorization', async () => {
    // FR-046 in the one place a user goes looking for the answer. "Nothing" said in words,
    // with the two things that would change it named — not an empty cell.
    render(<TargetDetailPanel projectId={PROJECT_ID} targetId={TARGET_ID} onClose={vi.fn()} />, { wrapper: MemoryRouter });

    expect(await screen.findByText(/An affirmed claim is not an authorization/i)).toBeVisible();
  });

  it('shows a verified target as verified rather than as a warning', async () => {
    // The status pill was an inline ternary that had no `verified` branch, because nothing
    // could reach that status until this story. Sharing the helper with the list is what
    // stopped the two screens disagreeing about a state they both render.
    mocked.fetchTarget.mockResolvedValue(
      detail({
        status: 'verified',
        scan_eligible: true,
        authorization_basis: { form: 'ownership', expires_at: '2026-11-10T10:00:00Z' },
        verification: {
          verified_at: '2026-08-12T10:00:00Z',
          expires_at: '2026-11-10T10:00:00Z',
          recent_attempts: [],
        },
      }),
    );
    render(<TargetDetailPanel projectId={PROJECT_ID} targetId={TARGET_ID} onClose={vi.fn()} />, { wrapper: MemoryRouter });

    const pill = await screen.findByText('verified');
    expect(pill.closest('[data-status]')).toHaveAttribute('data-status', 'verified');
    expect(screen.getByText('Scannable')).toBeVisible();
  });
});
