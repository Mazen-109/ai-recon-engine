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
import { ApiError } from '../src/services/api';
import * as targetsApi from '../src/services/targets';

vi.mock('../src/services/targets', async () => {
  const actual = await vi.importActual<typeof targetsApi>('../src/services/targets');
  // `describeRefusal` stays real — it is the thing under test. Only the two calls that
  // reach the network are replaced.
  return { ...actual, createTarget: vi.fn(), fetchAttestationStatement: vi.fn() };
});

const mocked = targetsApi as unknown as {
  createTarget: ReturnType<typeof vi.fn>;
  fetchAttestationStatement: ReturnType<typeof vi.fn>;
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
