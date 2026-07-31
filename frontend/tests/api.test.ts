/**
 * T051 — API client behaviour.
 *
 * The token-storage assertion is the important one. `localStorage` is readable by any
 * injected script, so persisting an access token there is the standard XSS theft path
 * (research.md R11). A future refactor "for convenience" would be silent without a
 * test that says so.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, getAccessToken, request, setAccessToken } from '@/services/api';

const originalFetch = globalThis.fetch;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('token storage', () => {
  beforeEach(() => {
    setAccessToken(null);
    localStorage.clear();
    sessionStorage.clear();
  });

  it('never writes the access token to web storage', () => {
    setAccessToken('super-secret-access-token');

    expect(getAccessToken()).toBe('super-secret-access-token');
    expect(JSON.stringify(localStorage)).not.toContain('super-secret-access-token');
    expect(JSON.stringify(sessionStorage)).not.toContain('super-secret-access-token');
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it('clears the token on sign-out', () => {
    setAccessToken('t');
    setAccessToken(null);
    expect(getAccessToken()).toBeNull();
  });
});

describe('request', () => {
  beforeEach(() => {
    setAccessToken(null);
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('attaches the bearer token when one is held', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }));
    globalThis.fetch = fetchMock;
    setAccessToken('abc123');

    await request('/me');

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer abc123');
  });

  it('sends credentials so the HttpOnly refresh cookie travels', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }));
    globalThis.fetch = fetchMock;

    await request('/me');

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
    expect(init.credentials).toBe('include');
  });

  it('refreshes once on 401 and retries the original request', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ title: 'Not Authenticated', status: 401 }, 401))
      .mockResolvedValueOnce(
        jsonResponse({ access_token: 'fresh', token_type: 'Bearer', expires_in: 900 }),
      )
      .mockResolvedValueOnce(jsonResponse({ id: 'u-1' }));
    globalThis.fetch = fetchMock;

    const result = await request<{ id: string }>('/me');

    expect(result.id).toBe('u-1');
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[1]?.[0]).toContain('/auth/refresh');
    expect(getAccessToken()).toBe('fresh');
  });

  it('does not loop when the refresh itself fails', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ title: 'Not Authenticated', status: 401 }, 401))
      .mockResolvedValueOnce(jsonResponse({ title: 'Not Authenticated', status: 401 }, 401));
    globalThis.fetch = fetchMock;

    await expect(request('/me')).rejects.toBeInstanceOf(ApiError);
    // Original + refresh attempt. A third call would mean an infinite retry.
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(getAccessToken()).toBeNull();
  });

  it('surfaces problem details as a typed error', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(
      jsonResponse(
        {
          type: 'https://recon.local/problems/conflict',
          title: 'Conflict',
          status: 409,
          detail: 'A project with that name already exists.',
          error_code: 'conflict',
        },
        409,
      ),
    );

    await expect(request('/projects', { method: 'POST', body: { name: 'x' } })).rejects.toMatchObject(
      { status: 409, code: 'conflict' },
    );
  });

  it('handles 204 with no body', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    await expect(request('/projects/1', { method: 'DELETE' })).resolves.toBeUndefined();
  });
});
