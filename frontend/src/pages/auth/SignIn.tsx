/**
 * T079 — sign in.
 *
 * Two server responses need distinct handling:
 *
 * * `email_not_confirmed` — offer to resend, because the account exists and the user
 *   is simply stuck. The server only returns this to someone who supplied the correct
 *   password, so surfacing it here does not leak whether an address is registered.
 * * `429` — show the wait rather than letting the user hammer a locked account and
 *   extend their own lockout.
 */

import { useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { describeProblem, problemCode, resendConfirmation, useAuth } from '../../services/auth';

function useCountdown(seconds: number | null): number {
  const [left, setLeft] = useState(seconds ?? 0);
  useEffect(() => {
    setLeft(seconds ?? 0);
    if (seconds === null) return;
    const id = setInterval(() => { setLeft((v) => (v > 0 ? v - 1 : 0)); }, 1000);
    return () => { clearInterval(id); };
  }, [seconds]);
  return left;
}

export function SignInPage(): JSX.Element {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [unconfirmed, setUnconfirmed] = useState(false);
  const [retryAfter, setRetryAfter] = useState<number | null>(null);
  const [resent, setResent] = useState(false);
  const [busy, setBusy] = useState(false);

  const waitFor = useCountdown(retryAfter);

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setUnconfirmed(false);
    try {
      await signIn(email, password);
      // Return the user where they were headed before the guard intercepted them.
      const from = (location.state as { from?: string } | null)?.from ?? '/';
      // `void`, not `await`: react-router 7 returns a promise from navigate() where 6
      // returned void. Awaiting it would hold `finally` open until the navigation
      // settles — by which point this component is unmounted — and would route a
      // navigation rejection into the catch block above, reporting it as a sign-in
      // failure. Fire-and-forget is the v6 behaviour this code was written against.
      void navigate(from, { replace: true });
    } catch (err) {
      const code = problemCode(err);
      if (code === 'email_not_confirmed') {
        setUnconfirmed(true);
      } else if (code === 'rate_limited') {
        const retry = (err as { problem?: { retry_after?: number }; retry_after?: number });
        setRetryAfter(retry.problem?.retry_after ?? retry.retry_after ?? 900);
      }
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  const locked = waitFor > 0;

  return (
    <main>
      <h1>Sign in</h1>
      <form onSubmit={(e) => void onSubmit(e)} noValidate>
        <label htmlFor="email">Email address</label>
        <input
          id="email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => { setEmail(e.target.value); }}
          required
        />

        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => { setPassword(e.target.value); }}
          required
        />

        {error !== null && !unconfirmed && (
          <p role="alert">
            {locked
              ? `Too many attempts. Try again in ${String(Math.ceil(waitFor / 60))} minute${
                  waitFor > 60 ? 's' : ''
                }.`
              : error}
          </p>
        )}

        {unconfirmed && (
          <div role="alert">
            <p>Confirm your email address before signing in.</p>
            {resent ? (
              <p>We have sent a new link to {email}.</p>
            ) : (
              <button
                type="button"
                onClick={() => {
                  void resendConfirmation(email).then(() => { setResent(true); });
                }}
              >
                Send a new confirmation link
              </button>
            )}
          </div>
        )}

        <button type="submit" disabled={busy || locked}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>

      <p>
        <Link to="/reset-password">Forgot your password?</Link>
      </p>
      <p>
        No account yet? <Link to="/register">Create one</Link>
      </p>
    </main>
  );
}
