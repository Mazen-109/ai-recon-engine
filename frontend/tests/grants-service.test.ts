/**
 * T093 — the requests the grant screens send, and the shapes they will accept back.
 *
 * Separate from `grants.test.tsx` for the reason `targets-service.test.ts` gives about its
 * own split: that file mocks this module wholesale to test the screens, which means the
 * bodies these functions actually build are never executed there. A form can pass every
 * interaction test while sending a field the endpoint refuses.
 *
 * Three things are worth their own assertions here.
 *
 * *The three required fields go out under the names the contract uses.* `evidence` is an
 * object, not two flat fields; `expires_at` is a timestamp, not the date string the input
 * yields. A rename on either side is a 400 the user cannot act on, from a form where they
 * did everything right.
 *
 * *`state` is parsed, never recomputed.* The schema takes the server's verdict. A client
 * that derived liveness from `expires_at` would disagree with the resolver whenever the
 * browser's clock is wrong, and it would disagree in the direction that gets acted on.
 *
 * *Optional fields are omitted rather than sent empty.* `scope_statement` is nullable on
 * the server, so sending `""` stores an empty statement where absent means "none recorded"
 * — a default quietly becoming an instruction.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { problemSchema } from '../src/lib/schemas';
import * as apiModule from '../src/services/api';
import { ApiError } from '../src/services/api';
import {
  attachGrant,
  describeGrantKind,
  describeGrantRefusal,
  describeGrantState,
  detachGrant,
  fetchGrant,
  listGrants,
  recordGrant,
  revokeGrant,
  splitScope,
} from '../src/services/grants';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  };
});

type MockedApi = {
  get: ReturnType<typeof vi.fn>;
  post: ReturnType<typeof vi.fn>;
  put: ReturnType<typeof vi.fn>;
  delete: ReturnType<typeof vi.fn>;
};

const { get, post, put, delete: del } = (apiModule as unknown as { api: MockedApi }).api;

const GRANT_ID = '11111111-1111-1111-1111-111111111111';
const PROJECT_ID = '44444444-4444-4444-4444-444444444444';
const TARGET_ID = '77777777-7777-7777-7777-777777777777';

const GRANT = {
  id: GRANT_ID,
  kind: 'bounty_program',
  name: 'Acme Public Bug Bounty',
  evidence: { kind: 'url', ref: 'https://acme.example/security/bounty' },
  scope_statement: null,
  effective_from: '2026-08-01T00:00:00Z',
  expires_at: '2026-11-01T00:00:00Z',
  revoked_at: null,
  state: 'live',
  scope_count: 2,
  attached_target_count: 0,
};

beforeEach(() => {
  vi.clearAllMocks();
  get.mockResolvedValue({ items: [GRANT], next_cursor: null });
  post.mockResolvedValue(GRANT);
  put.mockResolvedValue({});
  del.mockResolvedValue({ ...GRANT, state: 'revoked', revoked_at: '2026-08-12T10:00:00Z' });
});

describe('recordGrant', () => {
  it('sends the evidence as an object and the expiry as a timestamp', async () => {
    await recordGrant({
      kind: 'bounty_program',
      name: 'Acme Public Bug Bounty',
      evidenceKind: 'url',
      evidenceRef: 'https://acme.example/security/bounty',
      scope: ['acme-fixture.com', '1.1.1.0/24'],
      expiresAt: '2026-11-01T23:59:59.000Z',
    });

    expect(post).toHaveBeenCalledWith('/authorization-grants', {
      kind: 'bounty_program',
      name: 'Acme Public Bug Bounty',
      evidence: { kind: 'url', ref: 'https://acme.example/security/bounty' },
      scope: ['acme-fixture.com', '1.1.1.0/24'],
      expires_at: '2026-11-01T23:59:59.000Z',
    });
  });

  it('omits an empty scope statement rather than storing one', async () => {
    await recordGrant({
      kind: 'pentest_engagement',
      name: 'Q3 external',
      evidenceKind: 'document',
      evidenceRef: 'contracts/2026/acme-q3.pdf',
      scope: ['acme-fixture.com'],
      scopeStatement: null,
      expiresAt: '2026-11-01T23:59:59.000Z',
    });

    const body = post.mock.calls[0]?.[1] as Record<string, unknown>;
    expect(body).not.toHaveProperty('scope_statement');
  });

  it('sends a statement when there is one', async () => {
    await recordGrant({
      kind: 'customer_authorization',
      name: 'Northwind letter',
      evidenceKind: 'document',
      evidenceRef: 'contracts/northwind.pdf',
      scope: ['northwind-fixture.com'],
      scopeStatement: 'All public web properties.',
      expiresAt: '2026-11-01T23:59:59.000Z',
    });

    const body = post.mock.calls[0]?.[1] as Record<string, unknown>;
    expect(body['scope_statement']).toBe('All public web properties.');
  });
});

describe('listGrants', () => {
  it('defaults to no filter and lets the server pick', async () => {
    // The server's default is `live`, and duplicating that here would be a second place
    // for the answer to change. An absent parameter is an absent parameter.
    await listGrants();

    expect(get).toHaveBeenCalledWith('/authorization-grants');
  });

  it('passes the state, cursor and limit it is given', async () => {
    await listGrants({ state: 'all', cursor: 'opaque-cursor', limit: 10 });

    expect(get).toHaveBeenCalledWith('/authorization-grants?state=all&cursor=opaque-cursor&limit=10');
  });

  it('takes the server’s state verdict rather than deriving one', async () => {
    // The window here has closed, and the server says `live`. The client must not
    // second-guess it: its clock is the user's, and disagreeing with the resolver is the
    // failure direction that gets acted on.
    get.mockResolvedValue({
      items: [{ ...GRANT, expires_at: '2020-01-01T00:00:00Z', state: 'live' }],
      next_cursor: null,
    });

    const page = await listGrants();

    expect(page.items[0]?.state).toBe('live');
  });

  it('refuses a payload whose state is not one the contract names', async () => {
    get.mockResolvedValue({ items: [{ ...GRANT, state: 'probably_fine' }], next_cursor: null });

    await expect(listGrants()).rejects.toThrow();
  });
});

describe('fetchGrant', () => {
  it('reads the scope entries and the exclusions', async () => {
    get.mockResolvedValue({
      ...GRANT,
      scope: [
        { id: '22222222-2222-2222-2222-222222222222', kind: 'domain', value: 'acme-fixture.com' },
      ],
      exclusions: [],
    });

    const grant = await fetchGrant(GRANT_ID);

    expect(get).toHaveBeenCalledWith(`/authorization-grants/${GRANT_ID}`);
    expect(grant.scope[0]?.value).toBe('acme-fixture.com');
  });
});

describe('revokeGrant', () => {
  it('is a DELETE that returns the revoked grant', async () => {
    // Not a 204: the caller needs to see `state` and the count of targets that just lost
    // their basis, and a bodiless answer would make every client re-fetch to learn what
    // its own request did.
    const revoked = await revokeGrant(GRANT_ID);

    expect(del).toHaveBeenCalledWith(`/authorization-grants/${GRANT_ID}`);
    expect(revoked.state).toBe('revoked');
  });
});

describe('attach and detach', () => {
  /**
   * Both carry the **target's** version, not the grant's (T114, FR-034).
   *
   * These two write `authorization_grant_id` and `status` on the target row, so the
   * contract guards them with the same `If-Match` as the four lifecycle routes. Asserting
   * the third argument is the point of these two tests now: sending the grant's version
   * would be a plausible-looking mistake that produced a `409` for every attach.
   */
  it('attaches by grant id under the target, conditional on the target version', async () => {
    await attachGrant(PROJECT_ID, TARGET_ID, GRANT_ID, 3);

    expect(put).toHaveBeenCalledWith(
      `/projects/${PROJECT_ID}/targets/${TARGET_ID}/authorization`,
      { grant_id: GRANT_ID },
      3,
    );
  });

  it('detaches with no body, conditional on the target version', async () => {
    await detachGrant(PROJECT_ID, TARGET_ID, 7);

    expect(del).toHaveBeenCalledWith(
      `/projects/${PROJECT_ID}/targets/${TARGET_ID}/authorization`,
      undefined,
      7,
    );
  });
});

describe('splitScope', () => {
  it('turns a pasted block into entries and drops what is not one', () => {
    expect(splitScope('acme-fixture.com\n\n  1.1.1.0/24  \n \n')).toEqual([
      'acme-fixture.com',
      '1.1.1.0/24',
    ]);
  });

  it('answers empty for a field nobody filled in', () => {
    // The server refuses this as `grant_scope_empty`, and the form's submit stays disabled
    // — but the function has to be honest about it rather than inventing an entry.
    expect(splitScope('  \n\n ')).toEqual([]);
  });
});

describe('the display vocabulary', () => {
  it('names every grant kind in words rather than in the enum', () => {
    expect(describeGrantKind('bounty_program')).toBe('Bug bounty program');
    expect(describeGrantKind('pentest_engagement')).toBe('Penetration test engagement');
    expect(describeGrantKind('customer_authorization')).toBe('Customer authorization');
  });

  it('keeps expired and revoked as two words, not one', () => {
    // Both authorize nothing; one is renewed and the other reinstated. Collapsing them
    // would throw away the distinction the server keeps two fields to preserve.
    expect(describeGrantState('live')).toEqual({ tone: 'verified', label: 'Live' });
    expect(describeGrantState('expired')).toEqual({ tone: 'warning', label: 'Expired' });
    expect(describeGrantState('revoked')).toEqual({ tone: 'unavailable', label: 'Revoked' });
  });

  it('falls back to a sentence when the error is not an ApiError at all', () => {
    expect(describeGrantRefusal(new Error('the network went away'))).toMatch(/went wrong/i);
  });

  it('names a grant rule ahead of the generic detail', () => {
    const error = new ApiError(400, {
      type: 'https://recon.local/problems/validation_error',
      title: 'Validation Error',
      status: 400,
      detail: 'Refused.',
      rule: 'grant_expired',
    });

    expect(describeGrantRefusal(error)).toMatch(/outside its effective window/i);
  });

  it('names the scope entry a refusal is about, ahead of the rule’s sentence', () => {
    // A forty-line scope refused with the private-use sentence alone left the user to find
    // the line. The server now sends the entry as typed (open item, closed 2026-10-21).
    const error = new ApiError(400, {
      type: 'https://recon.local/problems/validation_error',
      title: 'Validation Error',
      status: 400,
      detail: 'Scope entry “10.0.0.0/24”: refused.',
      rule: 'address_private',
      field: 'scope',
      entry: '10.0.0.0/24',
    });

    const message = describeGrantRefusal(error);
    expect(message.startsWith('Scope entry “10.0.0.0/24”: ')).toBe(true);
    expect(message).toMatch(/private/i);
  });

  it('keeps `entry` when it parses a refusal', () => {
    // The problem schema is a Zod object, which drops keys it does not declare: without the
    // field there, the server could send the entry and the screen would never see it.
    const parsed = problemSchema.parse({
      type: 'https://recon.local/problems/validation_error',
      title: 'Validation Error',
      status: 400,
      rule: 'address_private',
      field: 'scope',
      entry: '10.0.0.0/24',
    });

    expect(parsed.entry).toBe('10.0.0.0/24');
  });
});
