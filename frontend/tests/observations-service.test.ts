/**
 * Spec 006 T032 — the observations/bridge API layer (US1 read side, US3 bridge).
 *
 * Thin calls, but they are where the response is *validated*. A schema that quietly accepted
 * a malformed payload would surface as a blank panel deeper in the tree, so the parse
 * failures are asserted alongside the happy paths.
 */

import { renderHook, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';

import { ApiError } from '../src/services/api';
import * as apiModule from '../src/services/api';
import {
  fetchObservations,
  setScanBridge,
  useObservations,
  observationSchema,
  bridgeConfigSchema,
} from '../src/services/observations';
import { SCAN_POLL_MS } from '../src/services/scans';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() },
    request: vi.fn(),
  };
});

type MockedApi = { put: ReturnType<typeof vi.fn> };
const api = (apiModule as unknown as { api: MockedApi }).api;
const request = apiModule.request as unknown as ReturnType<typeof vi.fn>;

const SCAN_ID = '33333333-3333-3333-3333-333333333333';

const OBSERVATION = {
  id: '11111111-1111-1111-1111-111111111111',
  scan_id: SCAN_ID,
  target_id: '22222222-2222-2222-2222-222222222222',
  kind: 'open_port' as const,
  tool: 'nmap',
  basis: 'ownership' as const,
  basis_grant_id: null,
  evidence_blob_id: null,
  data: { port: 443, service: 'https' },
  created_at: '2026-12-01T10:00:00Z',
};

const BRIDGE = {
  id: '44444444-4444-4444-4444-444444444444',
  scope: 'scan' as const,
  scan_id: SCAN_ID,
  kind: 'burp' as const,
  upstream_endpoint: 'http://127.0.0.1:8080',
  enabled: true,
  created_at: '2026-12-01T10:00:00Z',
};

beforeEach(() => vi.clearAllMocks());

describe('schemas mirror the server', () => {
  it('accepts a well-formed observation', () => {
    expect(() => observationSchema.parse(OBSERVATION)).not.toThrow();
  });

  it('rejects an unknown observation kind', () => {
    expect(() => observationSchema.parse({ ...OBSERVATION, kind: 'malware' })).toThrow();
  });

  it('accepts a well-formed bridge config', () => {
    expect(() => bridgeConfigSchema.parse(BRIDGE)).not.toThrow();
  });

  it('rejects a bridge with an unknown scope', () => {
    expect(() => bridgeConfigSchema.parse({ ...BRIDGE, scope: 'global' })).toThrow();
  });
});

describe('fetchObservations', () => {
  it('reads the scan-scoped list and validates each row', async () => {
    request.mockResolvedValue([OBSERVATION]);
    const rows = await fetchObservations(SCAN_ID);
    expect(request).toHaveBeenCalledWith(`/scans/${SCAN_ID}/observations`, {});
    expect(rows).toEqual([expect.objectContaining({ tool: 'nmap' })]);
  });

  it('forwards an abort signal when one is given', async () => {
    request.mockResolvedValue([]);
    const controller = new AbortController();
    await fetchObservations(SCAN_ID, controller.signal);
    expect(request).toHaveBeenCalledWith(`/scans/${SCAN_ID}/observations`, {
      signal: controller.signal,
    });
  });

  it('encodes the scan id into the path', async () => {
    request.mockResolvedValue([]);
    await fetchObservations('a b/c');
    const [path] = request.mock.calls[0] as [string, unknown];
    expect(path).toBe('/scans/a%20b%2Fc/observations');
  });

  it('rejects a malformed row rather than passing it on', async () => {
    request.mockResolvedValue([{ id: 'not-a-uuid' }]);
    await expect(fetchObservations(SCAN_ID)).rejects.toThrow();
  });
});

describe('setScanBridge', () => {
  it('PUTs the endpoint and the enabled flag, defaulting kind to burp', async () => {
    api.put.mockResolvedValue(BRIDGE);
    const saved = await setScanBridge(SCAN_ID, {
      upstream_endpoint: 'http://127.0.0.1:8080',
      enabled: true,
    });
    expect(api.put).toHaveBeenCalledWith(`/scans/${SCAN_ID}/bridge`, {
      kind: 'burp',
      upstream_endpoint: 'http://127.0.0.1:8080',
      enabled: true,
    });
    expect(saved.enabled).toBe(true);
  });

  it('carries an explicit off through', async () => {
    api.put.mockResolvedValue({ ...BRIDGE, enabled: false });
    const saved = await setScanBridge(SCAN_ID, {
      upstream_endpoint: 'http://127.0.0.1:8080',
      enabled: false,
    });
    const [, body] = api.put.mock.calls[0] as [string, { enabled: boolean }];
    expect(body.enabled).toBe(false);
    expect(saved.enabled).toBe(false);
  });

  it('validates the response rather than trusting it', async () => {
    api.put.mockResolvedValue({ ...BRIDGE, scope: 'nonsense' });
    await expect(
      setScanBridge(SCAN_ID, { upstream_endpoint: 'http://h', enabled: true }),
    ).rejects.toThrow();
  });
});

describe('useObservations', () => {
  it('never fetches for a null scan id', () => {
    const { result } = renderHook(() => useObservations(null));
    expect(request).not.toHaveBeenCalled();
    expect(result.current.observations).toBeNull();
    expect(result.current.error).toBeNull();
  });

  it('loads the rows on mount', async () => {
    request.mockResolvedValue([OBSERVATION]);
    const { result } = renderHook(() => useObservations(SCAN_ID));
    await waitFor(() => {
      expect(result.current.observations).toHaveLength(1);
    });
    expect(result.current.error).toBeNull();
  });

  it('reports a 404 as a not-found sentence', async () => {
    request.mockRejectedValue(
      new ApiError(404, { type: 'about:blank', title: 'Not Found', status: 404 }),
    );
    const { result } = renderHook(() => useObservations(SCAN_ID));
    await waitFor(() => {
      expect(result.current.error).toMatch(/does not exist/i);
    });
  });

  it('reports any other error generically', async () => {
    request.mockRejectedValue(new Error('network'));
    const { result } = renderHook(() => useObservations(SCAN_ID));
    await waitFor(() => {
      expect(result.current.error).toMatch(/could not be loaded/i);
    });
  });

  it('fetches once and does not poll when the scan is not live', async () => {
    vi.useFakeTimers();
    try {
      request.mockResolvedValue([OBSERVATION]);
      renderHook(() => useObservations(SCAN_ID, false));
      await vi.advanceTimersByTimeAsync(SCAN_POLL_MS * 3);
      expect(request).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('re-reads the rows on each poll while the scan is live', async () => {
    vi.useFakeTimers();
    try {
      request.mockResolvedValue([OBSERVATION]);
      renderHook(() => useObservations(SCAN_ID, true));
      expect(request).toHaveBeenCalledTimes(1);
      await vi.advanceTimersByTimeAsync(SCAN_POLL_MS);
      expect(request).toHaveBeenCalledTimes(2);
      await vi.advanceTimersByTimeAsync(SCAN_POLL_MS);
      expect(request).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });
});
