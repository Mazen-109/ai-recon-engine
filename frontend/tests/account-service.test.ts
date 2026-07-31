/**
 * Account API layer coverage (US4, T119–T121).
 *
 * Written for the same reason as `dashboard-service.test.ts`: after the page tests were
 * done, `account.ts` sat at **26% coverage**, because every one of them mocks the module
 * and the only thing it actually does — validate responses against the Zod schemas — was
 * never executed. That is the second time this phase-shaped hole has appeared, so it now
 * gets caught in the same pass rather than the next one.
 *
 * The T121 signal is covered separately in `session-ended.test.ts`, against the real
 * `request()` and a mocked `fetch` — the involuntary/deliberate distinction is decided by
 * control flow inside `api.ts` that no module-level test reaches.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  changePassword,
  fetchCurrentUser,
  listSecurityActivity,
  listSessions,
  revokeSession,
  updateProfile,
} from '../src/services/account';
import * as apiModule from '../src/services/api';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  };
});

type MockedApi = {
  get: ReturnType<typeof vi.fn>;
  post: ReturnType<typeof vi.fn>;
  patch: ReturnType<typeof vi.fn>;
  delete: ReturnType<typeof vi.fn>;
};

const api = (apiModule as unknown as { api: MockedApi }).api;

const USER = {
  id: '11111111-1111-1111-1111-111111111111',
  email: 'owner@example.com',
  display_name: 'Ada',
  status: 'active',
  timezone: 'Europe/London',
  last_login_at: '2026-07-30T10:00:00Z',
  created_at: '2026-07-01T10:00:00Z',
  organization: {
    id: '22222222-2222-2222-2222-222222222222',
    name: 'Acme Security',
    slug: 'acme-security',
    role: 'owner',
  },
};

const SESSION = {
  id: '33333333-3333-3333-3333-333333333333',
  is_current: true,
  device_description: 'Firefox on macOS',
  approximate_location: null,
  auth_factors: ['password'],
  issued_at: '2026-07-30T09:00:00Z',
  last_active_at: '2026-07-30T11:00:00Z',
  expires_at: '2026-07-30T11:30:00Z',
};

beforeEach(() => vi.clearAllMocks());

describe('fetchCurrentUser', () => {
  it('requests /me and parses the response', async () => {
    api.get.mockResolvedValue(USER);
    const user = await fetchCurrentUser();

    expect(api.get).toHaveBeenCalledWith('/me');
    expect(user.organization.role).toBe('owner');
    expect(user.timezone).toBe('Europe/London');
  });

  it('rejects a role the contract does not define', async () => {
    // Spec 009 widens this enum. Until then a server sending `admin` is a contract
    // mismatch, and failing loudly beats rendering a role the UI has no rules for.
    api.get.mockResolvedValue({ ...USER, organization: { ...USER.organization, role: 'admin' } });
    await expect(fetchCurrentUser()).rejects.toThrow();
  });

  it('rejects a response missing the organization', async () => {
    const withoutOrg: Record<string, unknown> = { ...USER };
    delete withoutOrg.organization;
    api.get.mockResolvedValue(withoutOrg);
    await expect(fetchCurrentUser()).rejects.toThrow();
  });
});

describe('updateProfile', () => {
  it('sends the patch body through and parses the result', async () => {
    api.patch.mockResolvedValue(USER);
    await updateProfile({ display_name: 'Grace', timezone: 'UTC' });
    expect(api.patch).toHaveBeenCalledWith('/me', { display_name: 'Grace', timezone: 'UTC' });
  });

  it('passes an explicit null through rather than dropping it', async () => {
    api.patch.mockResolvedValue({ ...USER, display_name: null });
    const updated = await updateProfile({ display_name: null });

    expect(api.patch).toHaveBeenCalledWith('/me', { display_name: null });
    expect(updated.display_name).toBeNull();
  });
});

describe('changePassword', () => {
  it('posts both fields', async () => {
    api.post.mockResolvedValue({ message: 'ok' });
    await changePassword({ current_password: 'a', new_password: 'b' });
    expect(api.post).toHaveBeenCalledWith('/me/password', {
      current_password: 'a',
      new_password: 'b',
    });
  });

  it('propagates a rejection rather than reporting success', async () => {
    api.post.mockRejectedValue(new Error('incorrect'));
    await expect(changePassword({ current_password: 'x', new_password: 'y' })).rejects.toThrow();
  });
});

describe('sessions', () => {
  it('unwraps the items array', async () => {
    api.get.mockResolvedValue({ items: [SESSION] });
    const rows = await listSessions();

    expect(api.get).toHaveBeenCalledWith('/me/sessions');
    expect(rows).toHaveLength(1);
    expect(rows[0]?.is_current).toBe(true);
  });

  it('rejects a session payload missing is_current', async () => {
    // The flag decides whether an "End session" button renders. Defaulting it would
    // offer the user a control that signs them out of the tab they are using.
    const withoutFlag: Record<string, unknown> = { ...SESSION };
    delete withoutFlag.is_current;
    api.get.mockResolvedValue({ items: [withoutFlag] });
    await expect(listSessions()).rejects.toThrow();
  });

  it('deletes by id', async () => {
    api.delete.mockResolvedValue(undefined);
    await revokeSession(SESSION.id);
    expect(api.delete).toHaveBeenCalledWith(`/me/sessions/${SESSION.id}`);
  });
});

describe('security activity', () => {
  it('requests the first page without a cursor', async () => {
    api.get.mockResolvedValue({ items: [], next_cursor: null });
    await listSecurityActivity();
    expect(api.get).toHaveBeenCalledWith('/me/security-activity');
  });

  it('encodes the cursor it is given', async () => {
    // Cursors are base64url and can contain characters that change meaning in a query
    // string if passed raw.
    api.get.mockResolvedValue({ items: [], next_cursor: null });
    await listSecurityActivity('a+b/c=');
    expect(api.get).toHaveBeenCalledWith('/me/security-activity?cursor=a%2Bb%2Fc%3D');
  });

  it('rejects an entry with an unrecognised outcome', async () => {
    api.get.mockResolvedValue({
      items: [
        {
          id: '44444444-4444-4444-4444-444444444444',
          action: 'auth.login_succeeded',
          outcome: 'maybe',
          occurred_at: '2026-07-30T11:00:00Z',
        },
      ],
      next_cursor: null,
    });
    await expect(listSecurityActivity()).rejects.toThrow();
  });
});
