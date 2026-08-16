/**
 * T043 — the add-target form: the affirmation gate, and one message per rule.
 *
 * Two properties, and they are the two things this screen exists to get right.
 *
 * **The affirmation blocks submission and says so.** FR-002 makes it a precondition, so the
 * button is disabled — and a disabled control whose reason is invisible is indistinguishable
 * from a broken one, which is why the blocking reason is asserted as text a user can read
 * rather than as an attribute.
 *
 * **Every refusal gets its own sentence.** FR-007's whole point is that "invalid" leaves the
 * user guessing, and these rules are unguessable: carrier-grade NAT, a public suffix, a
 * range that merely overlaps reserved space. The coverage test reads the rule enum out of
 * `contracts/openapi.yaml`, so a rule added to the contract fails here until someone writes
 * a sentence for it — the drift that would otherwise show up as a generic error on a screen
 * nobody re-tested.
 */

import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AddTarget } from '../src/pages/targets/AddTarget';
import { Exclusions } from '../src/pages/targets/Exclusions';
import { ApiError } from '../src/services/api';
import * as exclusionsApi from '../src/services/exclusions';
import * as targetsApi from '../src/services/targets';

vi.mock('../src/services/targets', async () => {
  const actual = await vi.importActual<typeof targetsApi>('../src/services/targets');
  // `describeRefusal` stays real — it is the thing under test. Only the two calls that
  // reach the network are replaced.
  return { ...actual, createTarget: vi.fn(), fetchAttestationStatement: vi.fn() };
});

vi.mock('../src/services/exclusions', async () => {
  const actual = await vi.importActual<typeof exclusionsApi>('../src/services/exclusions');
  // Same division: `describeExclusionRefusal` is under test and stays real, because the
  // two named refusals are the point of the screen.
  return { ...actual, addExclusion: vi.fn(), removeExclusion: vi.fn() };
});

const mocked = targetsApi as unknown as {
  createTarget: ReturnType<typeof vi.fn>;
  fetchAttestationStatement: ReturnType<typeof vi.fn>;
};

const mockedExclusions = exclusionsApi as unknown as {
  addExclusion: ReturnType<typeof vi.fn>;
  removeExclusion: ReturnType<typeof vi.fn>;
};

const STATEMENT = {
  text: 'I confirm that I am authorized to test this fixture target.',
  version: '2026-08-09',
};

const TARGET = {
  id: '77777777-7777-7777-7777-777777777777',
  project_id: '44444444-4444-4444-4444-444444444444',
  kind: 'domain' as const,
  value: 'example-fixture.com',
  status: 'unverified' as const,
  authorization_basis: null,
  scan_eligible: false,
  exclusion_count: 0,
  labels: [],
  version: 1,
  created_at: '2026-08-11T10:00:00Z',
  updated_at: '2026-08-11T10:00:00Z',
};

function refusal(rule: string, status = 400): ApiError {
  return new ApiError(status, {
    type: 'https://recon.local/problems/validation_error',
    title: 'Validation Error',
    status,
    detail: 'the server sentence, which is not what the form should show for a known rule',
    error_code: 'validation_error',
    rule,
  });
}

function mount() {
  return render(
    <AddTarget projectId={TARGET.project_id} projectName="Acme Corp" onCreated={vi.fn()} />,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mocked.fetchAttestationStatement.mockResolvedValue(STATEMENT);
  mocked.createTarget.mockResolvedValue(TARGET);
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('the authorization affirmation', () => {
  it('shows the statement the server will store, rather than a copy of its own', async () => {
    mount();

    expect(await screen.findByText(STATEMENT.text)).toBeInTheDocument();
  });

  it('blocks submission until it is affirmed', async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByText(STATEMENT.text);

    await user.type(screen.getByLabelText(/^value$/i), 'example-fixture.com');

    expect(screen.getByRole('button', { name: /add target/i })).toBeDisabled();
  });

  it('names itself as the blocking control while it is unticked', async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByText(STATEMENT.text);
    await user.type(screen.getByLabelText(/^value$/i), 'example-fixture.com');

    // Readable text, not an attribute: a user who cannot see why the button is dead has
    // the same experience as one looking at a broken form.
    expect(screen.getByText(/confirm the authorization statement/i)).toBeInTheDocument();
  });

  it('enables submission once it is ticked, and sends the version the server advertised', async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByText(STATEMENT.text);

    await user.type(screen.getByLabelText(/^value$/i), 'example-fixture.com');
    await user.click(screen.getByRole('checkbox', { name: /i confirm the statement/i }));
    await user.click(screen.getByRole('button', { name: /add target/i }));

    await waitFor(() => {
      expect(mocked.createTarget).toHaveBeenCalledWith(
        TARGET.project_id,
        expect.objectContaining({
          kind: 'domain',
          value: 'example-fixture.com',
          statementVersion: STATEMENT.version,
        }),
      );
    });
  });

  it('does not stay ticked for the next target', async () => {
    const user = userEvent.setup();
    mount();
    await screen.findByText(STATEMENT.text);

    await user.type(screen.getByLabelText(/^value$/i), 'example-fixture.com');
    const box = screen.getByRole('checkbox', { name: /i confirm the statement/i });
    await user.click(box);
    await user.click(screen.getByRole('button', { name: /add target/i }));

    // The claim is about one host. A box that survived a successful submit would collect
    // the next affirmation without the user making it.
    await waitFor(() => {
      expect(box).not.toBeChecked();
    });
  });

  it('refuses to offer a checkbox at all when the statement cannot be loaded', async () => {
    mocked.fetchAttestationStatement.mockRejectedValue(new Error('offline'));
    mount();

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /authorization statement could not be loaded/i,
    );
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /add target/i })).toBeDisabled();
  });
});

describe('refusals', () => {
  it.each([
    ['address_cgnat', /carrier-grade nat/i],
    ['domain_public_suffix', /public suffix/i],
    ['range_overlaps_reserved', /reserved space that must never be scanned/i],
    ['duplicate_target', /already has a target with that value/i],
  ])('renders its own message for %s', async (rule, expected) => {
    const user = userEvent.setup();
    mocked.createTarget.mockRejectedValue(refusal(rule));
    mount();
    await screen.findByText(STATEMENT.text);

    await user.type(screen.getByLabelText(/^value$/i), 'whatever-fixture.com');
    await user.click(screen.getByRole('checkbox', { name: /i confirm the statement/i }));
    await user.click(screen.getByRole('button', { name: /add target/i }));

    expect(await screen.findByText(expected)).toBeInTheDocument();
  });

  it('does not fall back to the server sentence for a rule it knows', async () => {
    const user = userEvent.setup();
    mocked.createTarget.mockRejectedValue(refusal('address_loopback'));
    mount();
    await screen.findByText(STATEMENT.text);

    await user.type(screen.getByLabelText(/^value$/i), '127.0.0.1');
    await user.click(screen.getByRole('checkbox', { name: /i confirm the statement/i }));
    await user.click(screen.getByRole('button', { name: /add target/i }));

    await screen.findByText(/loopback/i);
    expect(screen.queryByText(/the server sentence/i)).not.toBeInTheDocument();
  });

  it('falls back to the server sentence for a rule this build has never heard of', async () => {
    // A server that grows a category must not blank the form. The fallback is the
    // exception; the coverage test below is what keeps it from becoming the rule.
    const user = userEvent.setup();
    mocked.createTarget.mockRejectedValue(refusal('rule_from_the_future'));
    mount();
    await screen.findByText(STATEMENT.text);

    await user.type(screen.getByLabelText(/^value$/i), 'future-fixture.com');
    await user.click(screen.getByRole('checkbox', { name: /i confirm the statement/i }));
    await user.click(screen.getByRole('button', { name: /add target/i }));

    expect(await screen.findByText(/the server sentence/i)).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ *
 * The vocabulary, read from the contract rather than restated here.
 * ------------------------------------------------------------------ */

const CONTRACT = resolve(
  dirname(fileURLToPath(import.meta.url)),
  join('..', '..', 'specs', '003-target-management', 'contracts', 'openapi.yaml'),
);

/**
 * Rules the *server* can send that this form can never provoke, each with the screen that
 * will. Listed rather than ignored, so the coverage test stays a question about drift
 * instead of a question about which file happens to be open.
 */
const NOT_REACHABLE_FROM_THIS_FORM = new Set([
  'exclusion_outside_target',
  'exclusion_outside_grant_scope',
  'verification_not_applicable',
  'challenge_already_live',
  'version_conflict',
  'grant_evidence_missing',
  'grant_scope_empty',
  'grant_expiry_missing',
  'grant_window_invalid',
  'grant_expired',
  'grant_revoked',
  'outside_grant_scope',
  'no_authorization_basis',
]);

function documentedRules(): string[] {
  const yaml = readFileSync(CONTRACT, 'utf8');
  // The `rule:` enum inside `ValidationProblem`, which is the only enum in the document
  // that sits between those two keys.
  const block = /rule:\s*\n\s*type: string[\s\S]*?enum:\s*\n([\s\S]*?)\n\s*field:/.exec(yaml);
  const captured = block?.[1];
  if (captured === undefined) throw new Error('the ValidationProblem rule enum was not found');
  return [...captured.matchAll(/-\s+([a-z_]+)/g)].flatMap((match) =>
    match[1] === undefined ? [] : [match[1]],
  );
}

describe('the rule vocabulary', () => {
  it('finds the enum in the contract', () => {
    // Otherwise the coverage assertion below passes over an empty list.
    expect(documentedRules().length).toBeGreaterThanOrEqual(13);
  });

  it('has a sentence for every rule this form can provoke', () => {
    const known = new Set(targetsApi.knownRules);
    const missing = documentedRules().filter(
      (rule) => !known.has(rule) && !NOT_REACHABLE_FROM_THIS_FORM.has(rule),
    );

    expect(missing).toEqual([]);
  });

  it('claims no rule the contract does not define', () => {
    const documented = new Set(documentedRules());
    expect(targetsApi.knownRules.filter((rule) => !documented.has(rule))).toEqual([]);
  });

  it('gives every known rule a distinct sentence', () => {
    // Two rules sharing one message is the generic error wearing a costume.
    const messages = targetsApi.knownRules.map((rule) => targetsApi.describeRefusal(refusal(rule)));
    expect(new Set(messages).size).toBe(messages.length);
  });
});

/* ------------------------------------------------------------------ *
 * T104 — exclusions (US5).
 *
 * The screen is the same component at two levels, so the tests are written against the
 * one that carries the sharper consequence: an exclusion on a *target* narrows the whole
 * organization, and the copy has to say so before a user clicks anything.
 *
 * The two refusals matter more here than anywhere else in the product, because the fix
 * for each is a different action on a different screen. `exclusion_outside_target` means
 * "you are on the wrong target"; a generic "invalid" would send a user to edit the value
 * they typed correctly.
 * ------------------------------------------------------------------ */

const EXCLUSION = {
  id: '55555555-5555-5555-5555-555555555555',
  kind: 'domain' as const,
  value: 'legacy.example-fixture.com',
  created_at: '2026-08-12T10:00:00Z',
};

const TARGET_OWNER = {
  level: 'target' as const,
  projectId: TARGET.project_id,
  targetId: TARGET.id,
};

function mountExclusions(
  exclusions: exclusionsApi.Exclusion[] = [],
  onChanged: (next: exclusionsApi.Exclusion[]) => void = vi.fn(),
) {
  return render(
    <Exclusions owner={TARGET_OWNER} exclusions={exclusions} onChanged={onChanged} />,
  );
}

describe('managing exclusions', () => {
  beforeEach(() => {
    mockedExclusions.addExclusion.mockResolvedValue(EXCLUSION);
    mockedExclusions.removeExclusion.mockResolvedValue(undefined);
  });

  it('says the list is empty in words rather than leaving the region blank', () => {
    mountExclusions();

    expect(screen.getByText(/every host inside this target is in scope/i)).toBeInTheDocument();
  });

  it('states the organization-wide reach before anything is added', () => {
    // FR-013 is the surprising part of this feature: the narrowing is not scoped to the
    // target it hangs off. A user who learns that after the fact learns it from a scan
    // that did not run.
    mountExclusions();

    expect(screen.getByText(/across this whole organization/i)).toBeInTheDocument();
  });

  it('sends the entered value and hands back the extended set', async () => {
    const user = userEvent.setup();
    const onChanged = vi.fn();
    mountExclusions([], onChanged);

    await user.type(screen.getByLabelText(/exclude a host/i), EXCLUSION.value);
    await user.click(screen.getByRole('button', { name: /add exclusion/i }));

    await waitFor(() => {
      expect(mockedExclusions.addExclusion).toHaveBeenCalledWith(TARGET_OWNER, EXCLUSION.value);
    });
    expect(onChanged).toHaveBeenCalledWith([EXCLUSION]);
  });

  it('will not submit an empty value', () => {
    mountExclusions();

    expect(screen.getByRole('button', { name: /add exclusion/i })).toBeDisabled();
  });

  it('names the wrong-target refusal and keeps what was typed', async () => {
    const user = userEvent.setup();
    mockedExclusions.addExclusion.mockRejectedValue(refusal('exclusion_outside_target'));
    mountExclusions();

    await user.type(screen.getByLabelText(/exclude a host/i), 'somewhere-else.com');
    await user.click(screen.getByRole('button', { name: /add exclusion/i }));

    expect(await screen.findByText(/not inside this target/i)).toBeInTheDocument();
    // The fix is usually "add it to a different target", so clearing the field would make
    // the user retype the value they were told was in the wrong place.
    expect(screen.getByLabelText(/exclude a host/i)).toHaveValue('somewhere-else.com');
  });

  it('names a duplicate from the status alone, since the 409 carries no rule', async () => {
    const user = userEvent.setup();
    mockedExclusions.addExclusion.mockRejectedValue(
      new ApiError(409, {
        type: 'https://recon.local/problems/conflict',
        title: 'Conflict',
        status: 409,
        detail: 'That value is already excluded here.',
      }),
    );
    mountExclusions();

    await user.type(screen.getByLabelText(/exclude a host/i), EXCLUSION.value);
    await user.click(screen.getByRole('button', { name: /add exclusion/i }));

    expect(await screen.findByText(/already excluded here/i)).toBeInTheDocument();
  });

  it('lists what is excluded, with a remove control named after the host', () => {
    mountExclusions([EXCLUSION]);

    expect(screen.getByText(EXCLUSION.value)).toBeInTheDocument();
    // Not "Remove": a column of identically-announced buttons is a screen reader reading
    // out the same sentence for controls that put different hosts back in scope.
    expect(
      screen.getByRole('button', { name: `Stop excluding ${EXCLUSION.value}` }),
    ).toBeInTheDocument();
  });

  it('removes one and hands back the shortened set', async () => {
    const user = userEvent.setup();
    const onChanged = vi.fn();
    mountExclusions([EXCLUSION], onChanged);

    await user.click(screen.getByRole('button', { name: `Stop excluding ${EXCLUSION.value}` }));

    await waitFor(() => {
      expect(mockedExclusions.removeExclusion).toHaveBeenCalledWith(TARGET_OWNER, EXCLUSION.id);
    });
    expect(onChanged).toHaveBeenCalledWith([]);
  });

  it('speaks the grant copy when it is a grant being narrowed', () => {
    render(
      <Exclusions
        owner={{ level: 'grant', grantId: '66666666-6666-6666-6666-666666666666' }}
        exclusions={[]}
        onChanged={vi.fn()}
      />,
    );

    // FR-043's whole argument, in the sentence a user reads: the list belongs to the
    // program, not to each target the program happens to cover.
    expect(screen.getByText(/rather than copied onto every target/i)).toBeInTheDocument();
  });
});
