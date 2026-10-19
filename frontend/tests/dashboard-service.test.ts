/**
 * Dashboard API layer coverage (US3, T173).
 *
 * Written because `dashboard.ts` sat at **33% coverage** after the page and route tests
 * were done: every one of them mocks this module, so the one thing it actually does —
 * validate the response against `dashboardSummarySchema` — was never executed.
 *
 * That is the same shape as the bug the Phase 2–4 audit found. Mocking `useAuth` in every
 * page test hid an `AuthProvider` that was never mounted, and the two files left at 0%
 * were exactly the two that would have failed. A mocked module is a module nobody tested.
 *
 * The parse is the load-bearing part. `UnavailablePanel` must reject a payload carrying a
 * count, because a backend that started sending `{"state":"unavailable","total":0}` would
 * otherwise flow straight through to a panel that renders it (FR-023).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as apiModule from '../src/services/api';
import { fetchDashboardSummary } from '../src/services/dashboard';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  };
});

type MockedApi = { get: ReturnType<typeof vi.fn> };
const api = (apiModule as unknown as { api: MockedApi }).api;

const PROJECT = {
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Acme Corp',
  description: null,
  status: 'active' as const,
  archived_at: null,
  created_at: '2026-07-30T10:00:00Z',
  updated_at: '2026-07-30T10:00:00Z',
};

const SCAN = {
  id: '33333333-3333-3333-3333-333333333333',
  project_id: PROJECT.id,
  target_id: '44444444-4444-4444-4444-444444444444',
  target_value: 'acme-fixture.com',
  state: 'failed',
  reason: 'timed_out',
  basis: { form: 'ownership', grant_id: null },
  created_by: { id: '55555555-5555-5555-5555-555555555555', display_name: 'Ada' },
  attempt_count: 1,
  correlation_id: '66666666-6666-6666-6666-666666666666',
  created_at: '2026-07-30T12:00:00Z',
};

const SUMMARY = {
  projects: { state: 'available', total: 1, active: 1, archived: 0, recent: [PROJECT] },
  recent_activity: [
    {
      id: '22222222-2222-2222-2222-222222222222',
      action: 'auth.login_succeeded',
      outcome: 'success',
      occurred_at: '2026-07-30T11:00:00Z',
    },
  ],
  scans: {
    state: 'available',
    active_count: 0,
    recent: [],
    blocked_count_30d: 0,
    failed_count_30d: 0,
  },
  findings: { state: 'unavailable', reason: 'not_yet_implemented', available_in: 'spec-006' },
};

beforeEach(() => vi.clearAllMocks());

describe('fetchDashboardSummary', () => {
  it('requests the documented path', async () => {
    api.get.mockResolvedValue(SUMMARY);
    await fetchDashboardSummary();
    expect(api.get).toHaveBeenCalledWith('/dashboard/summary');
  });

  it('returns the parsed summary', async () => {
    api.get.mockResolvedValue(SUMMARY);
    const result = await fetchDashboardSummary();

    expect(result.projects.total).toBe(1);
    expect(result.projects.recent).toHaveLength(1);
    expect(result.recent_activity).toHaveLength(1);
    expect(result.scans.state).toBe('available');
    expect(result.findings.reason).toBe('not_yet_implemented');
  });

  it('accepts an unavailable panel without available_in', async () => {
    // The contract marks it optional, so a server that omits it is still valid.
    api.get.mockResolvedValue({
      ...SUMMARY,
      findings: { state: 'unavailable', reason: 'not_yet_implemented' },
    });
    const result = await fetchDashboardSummary();
    expect(result.findings.available_in).toBeUndefined();
  });

  it('accepts an empty first-run workspace', async () => {
    api.get.mockResolvedValue({
      ...SUMMARY,
      projects: { state: 'available', total: 0, active: 0, archived: 0, recent: [] },
      recent_activity: [],
    });
    const result = await fetchDashboardSummary();
    expect(result.projects.total).toBe(0);
    expect(result.projects.recent).toEqual([]);
  });
});

describe('response validation', () => {
  it('rejects a panel that claims to be available but has no counts', async () => {
    api.get.mockResolvedValue({
      ...SUMMARY,
      projects: { state: 'available', recent: [] },
    });
    await expect(fetchDashboardSummary()).rejects.toThrow();
  });

  it('rejects an unrecognised panel state', async () => {
    api.get.mockResolvedValue({
      ...SUMMARY,
      findings: { state: 'partially_available', reason: 'not_yet_implemented' },
    });
    await expect(fetchDashboardSummary()).rejects.toThrow();
  });

  it('rejects a scans panel that sums Blocked and Failed into one count', async () => {
    // Spec 004 FR-031. Two figures, never one: a server that sent a single
    // "unsuccessful" count would hide which scans policy stopped.
    const merged: Record<string, unknown> = { ...SUMMARY.scans, unsuccessful_count_30d: 2 };
    delete merged.blocked_count_30d;
    delete merged.failed_count_30d;
    api.get.mockResolvedValue({ ...SUMMARY, scans: merged });
    await expect(fetchDashboardSummary()).rejects.toThrow();
  });

  it('rejects a scans panel carrying more than five recent scans', async () => {
    const recent = Array.from({ length: 6 }, (_, i) => ({
      ...SCAN,
      id: `33333333-3333-3333-3333-33333333333${String(i)}`,
    }));
    // Five of the same rows parse, so the sixth is what is refused.
    api.get.mockResolvedValueOnce({
      ...SUMMARY,
      scans: { ...SUMMARY.scans, recent: recent.slice(1) },
    });
    await expect(fetchDashboardSummary()).resolves.toBeDefined();
    api.get.mockResolvedValue({ ...SUMMARY, scans: { ...SUMMARY.scans, recent } });
    await expect(fetchDashboardSummary()).rejects.toThrow();
  });

  it('rejects a missing panel outright rather than defaulting it', async () => {
    // Defaulting an absent `findings` to an empty-but-available panel is precisely the
    // fabrication FR-023 forbids — the client must not invent a state the server did not
    // send.
    const withoutFindings: Record<string, unknown> = { ...SUMMARY };
    delete withoutFindings.findings;
    api.get.mockResolvedValue(withoutFindings);
    await expect(fetchDashboardSummary()).rejects.toThrow();
  });

  it('rejects a non-numeric project count', async () => {
    api.get.mockResolvedValue({
      ...SUMMARY,
      projects: { ...SUMMARY.projects, total: 'many' },
    });
    await expect(fetchDashboardSummary()).rejects.toThrow();
  });

  it('propagates a transport failure rather than returning a blank summary', async () => {
    api.get.mockRejectedValue(new Error('network down'));
    await expect(fetchDashboardSummary()).rejects.toThrow(/network down/);
  });
});
