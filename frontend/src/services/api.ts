/**
 * T051 — API client with an in-memory access token and a refresh interceptor.
 *
 * research.md R11: the access token lives in a module-scoped variable and **never**
 * in `localStorage` or `sessionStorage`. Web storage is readable by any injected
 * script, so persisting a token there is the standard XSS token-theft path. The
 * refresh token is an `HttpOnly` cookie the browser sends automatically and script
 * cannot read at all.
 *
 * The cost is that a page reload loses the access token — which is why `bootstrap()`
 * silently exchanges the cookie for a fresh one on startup.
 */

import type {
  CodeSent,
  Problem,
  RecoveryStatus,
  SecondFactorChallenge,
  SecondFactorMethod,
  SignedIn,
  TokenResponse,
} from '@/lib/schemas';
import {
  codeSentSchema,
  loginResponseSchema,
  problemSchema,
  recoveryStatusSchema,
  signedInSchema,
  tokenResponseSchema,
} from '@/lib/schemas';

const API_BASE = '/api/v1';

let accessToken: string | null = null;
let refreshInFlight: Promise<boolean> | null = null;

type Listener = (authenticated: boolean) => void;
const listeners = new Set<Listener>();

type SessionEndedListener = () => void;
const sessionEndedListeners = new Set<SessionEndedListener>();

export function onAuthChange(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * T121 — fires when a session ends **involuntarily**: the refresh cookie was rejected
 * because the session was revoked elsewhere, or it expired past recovery.
 *
 * Deliberately separate from `onAuthChange(false)`, which also fires on a deliberate
 * sign-out. The two need opposite handling and conflating them produces one of two bad
 * outcomes: a user who clicked "sign out" is told their session was ended remotely and
 * wonders what happened, or a user whose session really was revoked mid-edit is dropped
 * on the sign-in page with no explanation and their work gone.
 */
export function onSessionEnded(listener: SessionEndedListener): () => void {
  sessionEndedListeners.add(listener);
  return () => sessionEndedListeners.delete(listener);
}

function notify(authenticated: boolean): void {
  for (const listener of listeners) listener(authenticated);
}

function notifySessionEnded(): void {
  for (const listener of sessionEndedListeners) listener();
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  notify(token !== null);
}

export function getAccessToken(): string | null {
  return accessToken;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly problem: Problem,
  ) {
    super(problem.detail ?? problem.title);
    this.name = 'ApiError';
  }

  get code(): string | undefined {
    return this.problem.error_code;
  }
}

/**
 * Exchange the refresh cookie for a new access token.
 *
 * Concurrent 401s must not each fire their own refresh: the server rotates the
 * refresh token on every use and treats a replayed one as theft, revoking the whole
 * session family (research.md R1). Two parallel refreshes would look exactly like
 * that attack. Hence the single in-flight promise.
 */
async function refresh(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
      });
      if (!response.ok) {
        setAccessToken(null);
        return false;
      }
      const parsed = tokenResponseSchema.safeParse(await response.json());
      if (!parsed.success) {
        setAccessToken(null);
        return false;
      }
      setAccessToken(parsed.data.access_token);
      return true;
    } catch {
      setAccessToken(null);
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

/** Restore a session after a page reload, using only the HttpOnly cookie. */
export async function bootstrap(): Promise<boolean> {
  return refresh();
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  // `| undefined` is required under `exactOptionalPropertyTypes`: the retry path
  // forwards the caller's signal verbatim, which may legitimately be undefined.
  signal?: AbortSignal | undefined;
  /**
   * T114 — the optimistic-locking precondition (FR-034). The version the client last read.
   *
   * A number rather than a string, and not defaulted: every target mutation requires one,
   * and a client that could omit it would get a `428` at runtime for something the type
   * system was in a position to catch. The retry path forwards it verbatim, so a request
   * replayed after a token refresh carries the same precondition — replaying without it
   * would turn a refreshed session into a last-write-wins.
   */
  ifMatch?: number | undefined;
  /**
   * Spec 004 — request headers beyond the ones this client owns. `Idempotency-Key` is the
   * reason: a scan start carries one so a double submit creates one scan (FR-007). The
   * retry path forwards them, for the same reason it forwards `ifMatch`.
   */
  headers?: Record<string, string> | undefined;
  /** Internal: prevents an infinite refresh loop. */
  retryOnUnauthorized?: boolean;
}

export async function request<T>(
  path: string,
  {
    method = 'GET',
    body,
    signal,
    ifMatch,
    headers: extraHeaders,
    retryOnUnauthorized = true,
  }: RequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = { ...extraHeaders };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (ifMatch !== undefined) headers['If-Match'] = String(ifMatch);

  const init: RequestInit = {
    method,
    headers,
    credentials: 'include',
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    ...(signal ? { signal } : {}),
  };

  const response = await fetch(`${API_BASE}${path}`, init);

  if (response.status === 401 && retryOnUnauthorized) {
    // Whether we were authenticated *before* the retry decides what this means. A 401 on
    // a request that carried no token is an ordinary "please sign in"; a 401 on one that
    // did, whose refresh then failed, is a session that ended under the user's feet.
    const wasAuthenticated = accessToken !== null;

    const refreshed = await refresh();
    if (refreshed) {
      return request<T>(path, {
        method,
        body,
        signal,
        ifMatch,
        headers: extraHeaders,
        retryOnUnauthorized: false,
      });
    }

    // The session is genuinely gone — revoked elsewhere (a password change in another
    // tab, or "sign out this device" from settings), or expired past refresh.
    setAccessToken(null);
    if (wasAuthenticated) notifySessionEnded();
  }

  if (response.status === 204) return undefined as T;

  const payload: unknown = await response.json().catch(() => ({}));

  if (!response.ok) {
    const parsed = problemSchema.safeParse(payload);
    throw new ApiError(
      response.status,
      parsed.success
        ? parsed.data
        : { type: 'about:blank', title: 'Request Failed', status: response.status },
    );
  }

  return payload as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, signal ? { signal } : {}),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body }),
  // T075. `PUT` arrived with the verification check, which is a request to bring a
  // resource's state up to date against the world rather than to create anything the
  // caller names — the one verb this client had no reason to speak until then.
  put: <T>(path: string, body?: unknown, ifMatch?: number) =>
    request<T>(path, { method: 'PUT', body, ifMatch }),
  patch: <T>(path: string, body?: unknown, ifMatch?: number) =>
    request<T>(path, { method: 'PATCH', body, ifMatch }),
  delete: <T>(path: string, body?: unknown, ifMatch?: number) =>
    request<T>(path, { method: 'DELETE', body, ifMatch }),
};

/**
 * The password step. An account with a second factor gets a challenge instead of a token
 * (Spec 005 FR-006): no token is set, and the pending sign-in it started lives in an
 * `HttpOnly` cookie this code never sees, which is the point (research R2).
 */
export async function login(
  email: string,
  password: string,
): Promise<TokenResponse | SecondFactorChallenge> {
  const result = loginResponseSchema.parse(
    await request<unknown>('/auth/login', {
      method: 'POST',
      body: { email, password },
      retryOnUnauthorized: false,
    }),
  );
  if ('second_factor_required' in result) return result;
  setAccessToken(result.access_token);
  return result;
}

/** The second step. Completes the pending sign-in the cookie names, once. */
export async function verifySecondFactor(
  method: SecondFactorMethod,
  code: string,
): Promise<SignedIn> {
  const result = signedInSchema.parse(
    await request<unknown>('/auth/second-factor/verify', {
      method: 'POST',
      body: { method, code },
      retryOnUnauthorized: false,
    }),
  );
  setAccessToken(result.access_token);
  return result;
}

export async function logout(): Promise<void> {
  try {
    await request<undefined>('/auth/logout', { method: 'POST', retryOnUnauthorized: false });
  } finally {
    setAccessToken(null);
  }
}

/** Spec 005 FR-029: ask for an emailed or texted code for the pending sign-in. It goes with
 * the `pending_sign_in` cookie, like `verifySecondFactor`, and sets no token. */
export async function sendSecondFactorCode(method: 'email_code' | 'sms_code'): Promise<CodeSent> {
  return codeSentSchema.parse(
    await request<unknown>('/auth/second-factor/send', {
      method: 'POST',
      body: { method },
      retryOnUnauthorized: false,
    }),
  );
}

/** Spec 005 FR-033: start a delayed recovery from the pending sign-in. Issues nothing. */
export async function startRecovery(): Promise<RecoveryStatus> {
  return recoveryStatusSchema.parse(
    await request<unknown>('/auth/recovery', { method: 'POST', retryOnUnauthorized: false }),
  );
}

/** Spec 005 FR-036: the announcement link. Every token gets the same answer. */
export async function cancelRecoveryByLink(token: string): Promise<{ message: string }> {
  return request<{ message: string }>('/auth/recovery/cancel', {
    method: 'POST',
    body: { token },
    retryOnUnauthorized: false,
  });
}
