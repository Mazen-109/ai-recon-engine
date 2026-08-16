/**
 * T104 — the requests the exclusion controls send, and the two refusals they translate.
 *
 * Separate from `targets.test.tsx` for the reason `grants-service.test.ts` gives about its
 * own split: that file mocks this module wholesale to test the screen, so the *paths* these
 * functions build are never executed there. One component serves two owners, and the only
 * thing that differs between them is the URL — which makes the URL the one thing a screen
 * test structurally cannot cover.
 *
 * `describeExclusionRefusal` is asserted here rather than only through the form because its
 * hardest case has no rule at all: the contract answers a duplicate with a plain `Problem`,
 * so the sentence is chosen from the status. A version that read `problem.rule` for that
 * case would fall through to the generic message and still look right in a screenshot.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as apiModule from '../src/services/api';
import { ApiError } from '../src/services/api';
import {
  addExclusion,
  describeExclusionRefusal,
  removeExclusion,
} from '../src/services/exclusions';
import type { ExclusionOwner } from '../src/services/exclusions';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  };
});

type MockedApi = { post: ReturnType<typeof vi.fn>; delete: ReturnType<typeof vi.fn> };

const { post, delete: del } = (apiModule as unknown as { api: MockedApi }).api;

const PROJECT_ID = '44444444-4444-4444-4444-444444444444';
const TARGET_ID = '77777777-7777-7777-7777-777777777777';
const GRANT_ID = '11111111-1111-1111-1111-111111111111';
const EXCLUSION_ID = '55555555-5555-5555-5555-555555555555';

const TARGET_OWNER: ExclusionOwner = {
  level: 'target',
  projectId: PROJECT_ID,
  targetId: TARGET_ID,
};
const GRANT_OWNER: ExclusionOwner = { level: 'grant', grantId: GRANT_ID };

const EXCLUSION = {
  id: EXCLUSION_ID,
  kind: 'domain',
  value: 'legacy.acme-fixture.com',
  created_at: '2026-08-12T10:00:00Z',
};

function problem(status: number, rule?: string): ApiError {
  return new ApiError(status, {
    type: 'https://recon.local/problems/validation_error',
    title: 'Validation Error',
    status,
    detail: 'the server sentence, which is not what the screen shows for a known refusal',
    ...(rule === undefined ? {} : { rule }),
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  post.mockResolvedValue(EXCLUSION);
  del.mockResolvedValue(undefined);
});

describe('addExclusion', () => {
  it('posts under the target when the owner is a target', async () => {
    await addExclusion(TARGET_OWNER, 'legacy.acme-fixture.com');

    expect(post).toHaveBeenCalledWith(
      `/projects/${PROJECT_ID}/targets/${TARGET_ID}/exclusions`,
      { value: 'legacy.acme-fixture.com' },
    );
  });

  it('posts under the grant when the owner is a grant', async () => {
    // The grant path is not under a project, because one grant covers targets in several
    // (FR-043). A path built from the target's shape would 404 for every program list.
    await addExclusion(GRANT_OWNER, 'out-of-scope.acme-fixture.com');

    expect(post).toHaveBeenCalledWith(`/authorization-grants/${GRANT_ID}/exclusions`, {
      value: 'out-of-scope.acme-fixture.com',
    });
  });

  it('sends no kind — the server infers it from the shape', async () => {
    await addExclusion(TARGET_OWNER, '1.1.1.7');

    expect(post).toHaveBeenCalledWith(expect.any(String), { value: '1.1.1.7' });
  });

  it('parses the created row rather than trusting the response', async () => {
    const created = await addExclusion(TARGET_OWNER, EXCLUSION.value);

    expect(created).toEqual(EXCLUSION);
  });

  it('rejects a response missing a contract field', async () => {
    // A silently-dropped `kind` would render an empty note under every row rather than
    // fail, which is the failure mode a parsed boundary exists to convert into an error.
    post.mockResolvedValue({ id: EXCLUSION_ID, value: 'legacy.acme-fixture.com' });

    await expect(addExclusion(TARGET_OWNER, EXCLUSION.value)).rejects.toThrow();
  });
});

describe('removeExclusion', () => {
  it('deletes under the target', async () => {
    await removeExclusion(TARGET_OWNER, EXCLUSION_ID);

    expect(del).toHaveBeenCalledWith(
      `/projects/${PROJECT_ID}/targets/${TARGET_ID}/exclusions/${EXCLUSION_ID}`,
    );
  });

  it('deletes under the grant', async () => {
    await removeExclusion(GRANT_OWNER, EXCLUSION_ID);

    expect(del).toHaveBeenCalledWith(
      `/authorization-grants/${GRANT_ID}/exclusions/${EXCLUSION_ID}`,
    );
  });
});

describe('describeExclusionRefusal', () => {
  it('names the wrong-target case and says what to do instead', () => {
    const message = describeExclusionRefusal(problem(400, 'exclusion_outside_target'));

    expect(message).toMatch(/not inside this target/i);
    expect(message).toMatch(/target that actually contains it/i);
  });

  it('names the wrong-scope case separately', () => {
    // Two levels, two fixes: one moves the exclusion, the other amends the grant. A
    // shared sentence would send half of the users to the wrong screen.
    const message = describeExclusionRefusal(problem(400, 'exclusion_outside_grant_scope'));

    expect(message).toMatch(/what this authorization declares/i);
    expect(message).not.toEqual(describeExclusionRefusal(problem(400, 'exclusion_outside_target')));
  });

  it('names a duplicate from the status, since the 409 carries no rule', () => {
    expect(describeExclusionRefusal(problem(409))).toMatch(/already excluded here/i);
  });

  it('falls through to the target vocabulary for a value rule', () => {
    // Exclusions are validated by the same rules targets are, so the sentences are reused
    // rather than copied — a second table would drift on the first wording change.
    expect(describeExclusionRefusal(problem(400, 'address_loopback'))).toMatch(/loopback/i);
  });

  it('falls back to the server sentence for a rule this build has never heard of', () => {
    expect(describeExclusionRefusal(problem(400, 'a_rule_from_the_future'))).toMatch(
      /the server sentence/i,
    );
  });
});
