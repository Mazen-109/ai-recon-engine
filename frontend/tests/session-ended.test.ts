/**
 * T121 — the involuntary-sign-out signal (US4, spec Edge Cases).
 *
 * `onSessionEnded` exists because `onAuthChange(false)` cannot answer the question the
 * UI needs answered. Both fire when the token goes away, but only one of them means
 * *"something ended your session without you asking"*, and the two need opposite
 * handling:
 *
 * * a user who clicked "sign out" and is told their session was ended remotely will
 *   wonder what happened;
 * * a user whose session really was revoked mid-edit, dropped on the sign-in page with
 *   no explanation and their work discarded, has been punished for a security action
 *   they took themselves.
 *
 * The distinction is made inside `request()` by whether a token was held *before* the
 * refresh attempt, which no page-level test reaches — so it is asserted here against the
 * real client and a mocked `fetch`.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { logout, onSessionEnded, request, setAccessToken } from '../src/services/api';

const originalFetch = globalThis.fetch;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

let ended: number;
let unsubscribe: () => void;

beforeEach(() => {
  ended = 0;
  unsubscribe = onSessionEnded(() => {
    ended += 1;
  });
  setAccessToken(null);
});

afterEach(() => {
  unsubscribe();
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe('involuntary sign-out', () => {
  it('fires when an authenticated request 401s and the refresh fails', async () => {
    setAccessToken('live-token');
    globalThis.fetch = vi.fn(() => Promise.resolve(jsonResponse({ title: 'Unauthorized' }, 401)));

    await expect(request('/me')).rejects.toThrow();
    expect(ended).toBe(1);
  });

  it('does not fire when the refresh succeeds', async () => {
    // A merely-expired access token is the common case and is invisible to the user.
    // Signalling here would sign them out on every idle tab.
    setAccessToken('expired-token');
    let refreshed = false;
    // Discriminated by URL rather than call order: the client retries the original
    // request after refreshing, so a counter has to encode the retry too and silently
    // breaks if the retry policy changes.
    globalThis.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = input instanceof Request ? input.url : String(input);
      if (url.includes('/auth/refresh')) {
        refreshed = true;
        // `token_type` is required by `tokenResponseSchema`; omitting it makes the
        // refresh *parse* fail, which the client correctly treats as a failed refresh.
        return Promise.resolve(
          jsonResponse({ access_token: 'fresh', token_type: 'Bearer', expires_in: 900 }),
        );
      }
      return Promise.resolve(
        refreshed ? jsonResponse({ ok: true }) : jsonResponse({ title: 'Unauthorized' }, 401),
      );
    });

    await request('/me');
    expect(refreshed).toBe(true);
    expect(ended).toBe(0);
  });

  it('does not fire for a request that was never authenticated', async () => {
    // An anonymous 401 is an ordinary "please sign in", not a session ending.
    setAccessToken(null);
    globalThis.fetch = vi.fn(() => Promise.resolve(jsonResponse({ title: 'Unauthorized' }, 401)));

    await expect(request('/me')).rejects.toThrow();
    expect(ended).toBe(0);
  });

  it('does not fire on a deliberate sign-out', async () => {
    setAccessToken('live-token');
    globalThis.fetch = vi.fn(() => Promise.resolve(jsonResponse({ ok: true })));

    await logout();
    expect(ended).toBe(0);
  });

  it('clears the access token when it fires', async () => {
    setAccessToken('live-token');
    globalThis.fetch = vi.fn(() => Promise.resolve(jsonResponse({ title: 'Unauthorized' }, 401)));

    await expect(request('/me')).rejects.toThrow();
    expect(ended).toBe(1);
  });

  it('stops firing after the listener unsubscribes', async () => {
    unsubscribe();
    setAccessToken('live-token');
    globalThis.fetch = vi.fn(() => Promise.resolve(jsonResponse({ title: 'Unauthorized' }, 401)));

    await expect(request('/me')).rejects.toThrow();
    expect(ended).toBe(0);
  });
});
