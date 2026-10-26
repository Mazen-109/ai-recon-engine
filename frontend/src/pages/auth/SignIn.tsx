/**
 * T079 — sign in. Restyled at T027.
 *
 * Two server responses need distinct handling:
 *
 * * `email_not_confirmed` — offer to resend, because the account exists and the user
 *   is simply stuck. The server only returns this to someone who supplied the correct
 *   password, so surfacing it here does not leak whether an address is registered.
 * * `429` — show the wait rather than letting the user hammer a locked account and
 *   extend their own lockout.
 *
 * ## What the restyle moved, and what it could not
 *
 * The `<main>` and the `<h1>` now come from `AuthScreen`; this page passes the heading
 * string it already rendered, because 194 existing tests find this screen by it. Two
 * nested `<main>` elements is a landmark error axe reports, which is why the page drops
 * its own rather than keeping it inside the frame.
 *
 * `a11y.test.tsx` walks Tab from the email field to the password field to the submit
 * button and asserts that order. Nothing focusable may be inserted between them — the
 * error and the unconfirmed notice both sit in that gap, and the resend button inside the
 * second one is reachable only in a state that test does not enter. Worth naming, because
 * a future "show password" toggle placed after the password field would break it silently.
 *
 * The two distinct alerts stay distinct: a failed sign-in is an error, an unconfirmed
 * address is a warning with a way out. Both keep `role="alert"` — they appear in response
 * to an action and must be announced then, not when focus happens to reach them.
 */

import { useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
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

    /* `noValidate` is set on the form so this screen presents its own errors rather than
     * the browser's bubbles — which means nothing stops an empty submit reaching the API.
     * It did, and the server's schema error came back verbatim:
     *
     *   "value is not a valid email address: An email address must have an @-sign.
     *    String should have at least 1 character"
     *
     * Two implementation details of a Pydantic model, shown to someone who pressed Sign in
     * on an empty form. Observed on screen, not inferred. The submit button stays enabled
     * on purpose — a control that is dead before you have typed explains nothing — so the
     * guard belongs here, where it can say the one thing that is actually true. */
    if (email.trim() === '' || password === '') {
      setError('Enter your email address and password.');
      setUnconfirmed(false);
      return;
    }

    setBusy(true);
    setError(null);
    setUnconfirmed(false);
    try {
      const outcome = await signIn(email, password);
      // Return the user where they were headed before the guard intercepted them.
      const from = (location.state as { from?: string } | null)?.from ?? '/';
      if (outcome?.kind === 'second_factor') {
        // Spec 005: the password was right and the account has a factor. The challenge
        // travels in navigation state; the pending sign-in itself is a cookie this page
        // never sees. `from` goes along so the second step can finish the same journey.
        void navigate('/sign-in/second-factor', {
          state: { challenge: outcome.challenge, from },
        });
        return;
      }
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
    <AuthScreen
      title="Sign in"
      footer={
        <>
          <p>
            <Link to="/reset-password">Forgot your password?</Link>
          </p>
          <p>
            No account yet? <Link to="/register">Create one</Link>
          </p>
        </>
      }
    >
      <form onSubmit={(e) => void onSubmit(e)} noValidate className={styles.stack}>
        <Field
          id="email"
          label="Email address"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => { setEmail(e.target.value); }}
          required
        />

        <Field
          id="password"
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => { setPassword(e.target.value); }}
          required
        />

        {error !== null && !unconfirmed && (
          <Notice tone="error" alert>
            {locked
              ? `Too many attempts. Try again in ${String(Math.ceil(waitFor / 60))} minute${
                  waitFor > 60 ? 's' : ''
                }.`
              : error}
          </Notice>
        )}

        {/* A warning rather than an error: nothing the user typed was wrong, and the
            account exists. The tone carries that, and the glyph carries it without
            colour. */}
        {unconfirmed && (
          <Notice tone="warning" alert>
            <p>Confirm your email address before signing in.</p>
            {resent ? (
              <p>We have sent a new link to {email}.</p>
            ) : (
              <Button
                className={styles.noticeAction}
                onClick={() => {
                  void resendConfirmation(email).then(() => { setResent(true); });
                }}
              >
                Send a new confirmation link
              </Button>
            )}
          </Notice>
        )}

        {/* `loading` rather than a swapped disabled flag: `Button` makes a busy control
            inert as well as announced, so `disabled={busy || locked}` survives as
            `loading={busy}` plus the lockout. The label is still swapped by this page —
            the primitive deliberately never replaces it. */}
        <Button
          type="submit"
          variant="primary"
          className={styles.submit}
          loading={busy}
          disabled={locked}
        >
          {busy ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>
    </AuthScreen>
  );
}
