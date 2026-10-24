/**
 * T080 — authentication state and the API calls behind the auth pages.
 *
 * The access token lives in module memory (services/api.ts), never in localStorage:
 * anything readable by JavaScript is readable by any XSS on the page. The refresh
 * token is an HttpOnly cookie the client never sees at all.
 *
 * Server errors are surfaced verbatim rather than reworded. The backend deliberately
 * distinguishes "does not meet the policy" from "known compromised password", and
 * flattening those into one generic message would send a user round the loop of
 * retrying variations of the same breached password.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { JSX, ReactNode } from 'react';

import {
  ApiError,
  api,
  bootstrap,
  getAccessToken,
  login as apiLogin,
  logout as apiLogout,
  onAuthChange,
  verifySecondFactor,
} from './api';
import type { SecondFactorChallenge, SecondFactorMethod, SignedIn } from '@/lib/schemas';

/**
 * What the password step led to (Spec 005). `undefined` is read as signed in, so a caller
 * that predates second factors, or a test stub that resolves to nothing, still works.
 */
export type SignInOutcome =
  | { kind: 'signed_in' }
  | { kind: 'second_factor'; challenge: SecondFactorChallenge };

/**
 * The subset of RFC 9457 the UI reads.
 *
 * Every field is declared `| undefined` explicitly because the project builds with
 * `exactOptionalPropertyTypes`: under that flag `detail?: string` and
 * `detail?: string | undefined` are different types, and the narrower one will not accept
 * the `Problem` shape `ApiError` actually carries.
 */
export interface ProblemDetail {
  detail?: string | undefined;
  error_code?: string | undefined;
  errors?: { field: string; message?: string | undefined }[] | undefined;
  retry_after?: number | undefined;
}

/** Pull the most actionable sentence out of an RFC 9457 problem response. */
export function describeProblem(error: unknown): string {
  const problem: ProblemDetail =
    error instanceof ApiError ? error.problem : ((error ?? {}));
  const fieldErrors = problem.errors;
  if (fieldErrors && fieldErrors.length > 0) {
    return fieldErrors.map((e) => e.message ?? 'Invalid value.').join(' ');
  }
  return problem.detail ?? 'Something went wrong. Please try again.';
}

/** The server's machine-readable reason, when there is one. */
export function problemCode(error: unknown): string | undefined {
  if (error instanceof ApiError) return error.code;
  return ((error ?? {}) as ProblemDetail).error_code;
}

export async function register(payload: {
  email: string;
  password: string;
  display_name?: string;
}): Promise<{ message: string }> {
  return api.post<{ message: string }>('/auth/register', payload);
}

export async function confirmEmail(token: string): Promise<{ message: string }> {
  return api.post<{ message: string }>('/auth/confirm-email', { token });
}

export async function resendConfirmation(email: string): Promise<{ message: string }> {
  return api.post<{ message: string }>('/auth/resend-confirmation', { email });
}

export async function requestPasswordReset(email: string): Promise<{ message: string }> {
  return api.post<{ message: string }>('/auth/password-reset/request', { email });
}

export async function confirmPasswordReset(
  token: string,
  newPassword: string,
): Promise<{ message: string }> {
  return api.post<{ message: string }>('/auth/password-reset/confirm', {
    token,
    new_password: newPassword,
  });
}

interface AuthState {
  authenticated: boolean;
  ready: boolean;
  signIn: (email: string, password: string) => Promise<SignInOutcome | undefined>;
  completeSecondFactor: (method: SecondFactorMethod, code: string) => Promise<SignedIn>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }): JSX.Element {
  const [authenticated, setAuthenticated] = useState<boolean>(getAccessToken() !== null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    // On a cold load the access token is gone (it only ever lived in memory) but the
    // refresh cookie may still be valid, so try once before deciding the user is out.
    let cancelled = false;
    void bootstrap().then((ok) => {
      if (!cancelled) {
        setAuthenticated(ok);
        setReady(true);
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  // `onAuthChange` reports a boolean, not the token itself.
  useEffect(() => onAuthChange((isAuthenticated) => { setAuthenticated(isAuthenticated); }), []);

  const signIn = useCallback(
    async (email: string, password: string): Promise<SignInOutcome> => {
      const result = await apiLogin(email, password);
      if ('second_factor_required' in result) {
        return { kind: 'second_factor', challenge: result };
      }
      setAuthenticated(true);
      return { kind: 'signed_in' };
    },
    [],
  );

  const completeSecondFactor = useCallback(
    async (method: SecondFactorMethod, code: string): Promise<SignedIn> => {
      const result = await verifySecondFactor(method, code);
      setAuthenticated(true);
      return result;
    },
    [],
  );

  const signOut = useCallback(async () => {
    await apiLogout();
    setAuthenticated(false);
  }, []);

  const value = useMemo<AuthState>(
    () => ({ authenticated, ready, signIn, completeSecondFactor, signOut }),
    [authenticated, ready, signIn, completeSecondFactor, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (ctx === null) {
    throw new Error('useAuth must be used inside an AuthProvider');
  }
  return ctx;
}
