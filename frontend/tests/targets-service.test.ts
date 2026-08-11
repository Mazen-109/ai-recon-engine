/**
 * T040 — the request body the add-target form sends, and the refusal helpers.
 *
 * The body is worth its own test rather than being covered incidentally through the form:
 * `affirmed` is the field FR-002 turns on, and a service that sent `false` — or omitted the
 * attestation — would produce a refusal the user cannot act on, from a form where they did
 * everything right. The optional fields matter for the mirror-image reason: sending
 * `labels: []` where the server distinguishes absent from empty is how a default quietly
 * becomes an instruction.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as apiModule from '../src/services/api';
import { ApiError } from '../src/services/api';
import {
  createTarget,
  describeRefusal,
  fetchAttestationStatement,
  refusalRule,
} from '../src/services/targets';

// Mocked the way `projects-service.test.ts` does it — replacing the `api` object rather
// than spying on its methods, because `api.post` is generic and a spy's inferred type
// widens it to something the compiler will not accept back.
vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } };
});

type MockedApi = {
  get: ReturnType<typeof vi.fn>;
  post: ReturnType<typeof vi.fn>;
};

const { get, post } = (apiModule as unknown as { api: MockedApi }).api;

const PROJECT_ID = '44444444-4444-4444-4444-444444444444';

const TARGET = {
  id: '77777777-7777-7777-7777-777777777777',
  project_id: PROJECT_ID,
  kind: 'domain',
  value: 'example-fixture.com',
  status: 'unverified',
  authorization_basis: null,
  scan_eligible: false,
  exclusion_count: 0,
  labels: [],
  version: 1,
  created_at: '2026-08-11T10:00:00Z',
  updated_at: '2026-08-11T10:00:00Z',
};

beforeEach(() => {
  vi.clearAllMocks();
  post.mockResolvedValue(TARGET);
  get.mockResolvedValue({ text: 'the wording', version: '2026-08-09' });
});

describe('createTarget', () => {
  it('affirms the attestation and sends the version it was given', async () => {
    await createTarget(PROJECT_ID, {
      kind: 'domain',
      value: 'example-fixture.com',
      statementVersion: '2026-08-09',
    });

    expect(post).toHaveBeenCalledWith(`/projects/${PROJECT_ID}/targets`, {
      kind: 'domain',
      value: 'example-fixture.com',
      attestation: { affirmed: true, statement_version: '2026-08-09' },
    });
  });

  it('omits labels and note rather than sending empty ones', async () => {
    await createTarget(PROJECT_ID, {
      kind: 'address',
      value: '198.51.100.10',
      statementVersion: '2026-08-09',
      labels: [],
      note: '',
    });

    const body = post.mock.calls.at(0)?.[1] as Record<string, unknown> | undefined;
    expect(body).not.toHaveProperty('labels');
    expect(body).not.toHaveProperty('note');
  });

  it('sends labels and a note when there are any', async () => {
    await createTarget(PROJECT_ID, {
      kind: 'domain',
      value: 'example-fixture.com',
      statementVersion: '2026-08-09',
      labels: ['prod'],
      note: 'external perimeter',
    });

    expect(post.mock.calls.at(0)?.[1]).toMatchObject({
      labels: ['prod'],
      note: 'external perimeter',
    });
  });

  it('parses the response, so a shape change fails here rather than in a component', async () => {
    post.mockResolvedValue({ ...TARGET, scan_eligible: 'no' });

    await expect(
      createTarget(PROJECT_ID, {
        kind: 'domain',
        value: 'example-fixture.com',
        statementVersion: '2026-08-09',
      }),
    ).rejects.toThrow();
  });
});

describe('fetchAttestationStatement', () => {
  it('reads the wording in force from the server', async () => {
    const statement = await fetchAttestationStatement();

    expect(get).toHaveBeenCalledWith('/attestation-statement');
    expect(statement).toEqual({ text: 'the wording', version: '2026-08-09' });
  });
});

describe('the refusal helpers', () => {
  it('reads the rule off a problem response', () => {
    const error = new ApiError(400, {
      type: 'about:blank',
      title: 'Validation Error',
      status: 400,
      rule: 'address_cgnat',
    });

    expect(refusalRule(error)).toBe('address_cgnat');
    expect(describeRefusal(error)).toMatch(/carrier-grade nat/i);
  });

  it('has no rule for something that is not a problem response at all', () => {
    // A network failure, an aborted request, a bug. There is no category to name, and
    // inventing one would be worse than the generic sentence.
    expect(refusalRule(new TypeError('Failed to fetch'))).toBeUndefined();
    expect(describeRefusal(new TypeError('Failed to fetch'))).toMatch(/something went wrong/i);
  });

  it('falls back to the server sentence for a problem that carries no rule', () => {
    const error = new ApiError(500, {
      type: 'about:blank',
      title: 'Internal Server Error',
      status: 500,
      detail: 'Something went wrong on our side. Please try again.',
    });

    expect(describeRefusal(error)).toBe('Something went wrong on our side. Please try again.');
  });

  it('says something when a problem carries neither rule nor detail', () => {
    const error = new ApiError(400, { type: 'about:blank', title: 'Bad Request', status: 400 });

    expect(describeRefusal(error)).toBe('That target was refused.');
  });
});
