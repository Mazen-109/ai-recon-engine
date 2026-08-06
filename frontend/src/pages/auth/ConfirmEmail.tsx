/**
 * T079 — the confirmation landing page. Restyled at T029.
 *
 * The link is single-use, so the *expected* failure here is a user opening it twice or
 * after 24 hours. The server cannot distinguish expired from consumed from unknown —
 * deliberately, so the endpoint cannot be used to probe which tokens existed — which
 * means this page must offer the one recovery that works for all three: request a new
 * link.
 *
 * ## The waiting state reserves the space the outcome will fill
 *
 * All three states are one screen swapping under the same heading, and the failure state
 * is the tallest: a sentence plus a form. Rendering the wait as a bare heading meant the
 * frame grew under the user at the moment the answer arrived. A `Skeleton` sized to the
 * lines that are coming is what that primitive exists for — it occupies the final
 * dimensions rather than drawing a spinner — and it adds no copy, which matters because
 * every string on this screen is deliberately vague about *why* a link failed.
 */

import { useEffect, useRef, useState } from 'react';
import type { JSX } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { confirmEmail, describeProblem, resendConfirmation } from '../../services/auth';

type Status = 'working' | 'confirmed' | 'failed' | 'missing';

export function ConfirmEmailPage(): JSX.Element {
  const [params] = useSearchParams();
  const token = params.get('token');

  const [status, setStatus] = useState<Status>(token ? 'working' : 'missing');
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState('');
  const [resent, setResent] = useState(false);

  /* The token this redeems is single-use, so this effect must fire *once per token* — not
   * once per mount. The `cancelled` flag below guards the state update; it cannot guard the
   * request, which has already left.
   *
   * Under StrictMode React deliberately mounts, unmounts and remounts in development, so
   * two redemptions raced for the same token. The server answered one 200 and one 400, and
   * the screen showed whichever landed last: a valid, first-use link displayed "That link
   * did not work" about half the time, on an account it had just successfully confirmed.
   * Reproduced in the browser against a fresh token, then verified in the database — the
   * user was confirmed while being told to request a new link.
   *
   * What this must *not* become is a plain "have I run before" guard. Skipping the second
   * run outright leaves the only live request owned by the first, whose cleanup already set
   * `cancelled` — so the answer arrives and is discarded, and the page waits on a skeleton
   * forever. The suite catches exactly that.
   *
   * So the ref holds the in-flight promise rather than a boolean: the request is created
   * once per token, and every mount attaches its own handlers to it. One redemption, and
   * whichever mount is alive when it settles is the one that renders the result. */
  const pending = useRef<{ token: string; result: Promise<unknown> } | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;

    if (pending.current?.token !== token) {
      pending.current = { token, result: confirmEmail(token) };
    }

    pending.current.result
      .then(() => {
        if (!cancelled) setStatus('confirmed');
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(describeProblem(err));
          setStatus('failed');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [token]);

  if (status === 'working') {
    return (
      <AuthScreen title="Confirming your email…">
        <Skeleton lines={3} />
      </AuthScreen>
    );
  }

  if (status === 'confirmed') {
    return (
      <AuthScreen title="Email confirmed" footer={<Link to="/sign-in">Sign in</Link>}>
        <p className={styles.prose}>Your account is active.</p>
      </AuthScreen>
    );
  }

  return (
    <AuthScreen title="That link did not work">
      {/* The failure state is the only one with two blocks in the body, which is why it is
          the only one that wraps them — the frame's body slot carries no rhythm of its own
          on purpose, so a screen with one block gets no stray leading. */}
      <div className={styles.stack}>
        {/* Still `role="alert"`: it arrives after the page has rendered, when the request
            resolves, so a screen-reader user who has already moved on needs to be told. */}
        <Notice tone="error" alert>
          {error ?? 'This page needs a confirmation link from your email.'} Links work once and
          expire after 24 hours.
        </Notice>

        {resent ? (
          <p className={styles.prose}>If that address is eligible, a new link is on its way.</p>
        ) : (
          <form
            className={styles.stack}
            onSubmit={(e) => {
              e.preventDefault();
              void resendConfirmation(email).then(() => { setResent(true); });
            }}
          >
            <Field
              id="email"
              label="Send a new link to"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => { setEmail(e.target.value); }}
              required
            />
            <Button type="submit" variant="primary" className={styles.submit}>
              Send a new link
            </Button>
          </form>
        )}
      </div>
    </AuthScreen>
  );
}
