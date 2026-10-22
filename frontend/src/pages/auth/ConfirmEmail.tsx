/**
 * T079 — the confirmation landing page. Restyled at T029.
 *
 * The link is single-use, so the *expected* failure here is a user opening it twice or
 * after 24 hours. The server cannot distinguish expired from consumed from unknown —
 * deliberately, so the endpoint cannot be used to probe which tokens existed — which
 * means this page must offer the one recovery that works for all three: request a new
 * link.
 *
 * ## A refused link leads with "already used"
 *
 * Of the three, the reopened link is the one users actually hit: the email is still in the
 * inbox, and the account behind it is already active. So the `invalid_token` refusal says
 * the link has been used and offers sign-in first, with the resend kept below it for the
 * expired case the same code covers. Any other failure (the request never landed, a 429)
 * says nothing about the link, because the page does not know anything about it.
 *
 * Nothing is kept in browser storage to tell a spent link from an expired one. That would
 * mean storing a single-use token where any script on the origin can read it, which is a
 * credential decision rather than a UX one, and it was decided against on 2026-10-22. The
 * token stays single-use and nothing about it is stored on the client.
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

import { useState } from 'react';
import type { JSX } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { useOncePerKey } from '../../lib/useOncePerKey';
import {
  confirmEmail,
  describeProblem,
  problemCode,
  resendConfirmation,
} from '../../services/auth';

type Status = 'working' | 'confirmed' | 'used' | 'failed' | 'missing';

export function ConfirmEmailPage(): JSX.Element {
  const [params] = useSearchParams();
  const token = params.get('token');

  const [email, setEmail] = useState('');
  const [resent, setResent] = useState(false);

  /* The token this redeems is single-use, so the request must be made *once per token* — not
   * once per mount. `useOncePerKey` owns that guarantee and its header records the bug it was
   * extracted from: StrictMode's double-mount racing two redemptions, which showed "That link
   * did not work" on an account it had just confirmed.
   *
   * Two footguns moved into the hook with it. The request cannot be guarded by the effect's
   * cleanup flag, because by then it has already left; and the guard must not become a plain
   * "have I run before" boolean, which strands the only live request on the unmounted first
   * run and leaves this page on its skeleton forever. Both are asserted in
   * `tests/use-once-per-key.test.tsx` now rather than only through this screen. */
  const confirmation = useOncePerKey(token, confirmEmail);

  const status: Status =
    token === null
      ? 'missing'
      : confirmation.status === 'done'
        ? 'confirmed'
        : confirmation.status === 'failed'
          ? problemCode(confirmation.error) === 'invalid_token'
            ? 'used'
            : 'failed'
          : 'working';

  const error = confirmation.status === 'failed' ? describeProblem(confirmation.error) : null;

  // Shared by both failure screens.
  const resend =
    resent ? (
      <p className={styles.prose}>If that address is eligible, a new link is on its way.</p>
    ) : (
      <form
        className={styles.stack}
        onSubmit={(e) => {
          e.preventDefault();
          // Same shape and same reasoning as `ResetPassword`'s request form, which
          // documents it at length: the reply below is deliberately uniform, so there is
          // nothing to tell the user either way — but the promise still rejects on a
          // transport failure or a 429, and an unhandled rejection is a console error in
          // the browser and a non-zero `vitest` exit when a test walks this path.
          // Swallowing is the deliberate half of refusing to be an enumeration oracle.
          void resendConfirmation(email)
            .catch(() => undefined)
            .finally(() => { setResent(true); });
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
    );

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

  if (status === 'used') {
    return (
      <AuthScreen
        title="This link has already been used"
        footer={<Link to="/sign-in">Sign in</Link>}
      >
        <div className={styles.stack}>
          {/* `status`, not `alert`: this is the expected outcome of reopening the email, not
              something that just went wrong, so it is announced politely. */}
          <Notice tone="info" status>
            If you confirmed your email with it, your account is active and you can sign in.
          </Notice>
          <p className={styles.prose}>
            Not confirmed yet? Links work once and expire after 24 hours, so ask for a new one.
          </p>
          {resend}
        </div>
      </AuthScreen>
    );
  }

  return (
    <AuthScreen title="That link did not work">
      {/* The failure states are the only ones with more than one block in the body, which is
          why only they wrap them — the frame's body slot carries no rhythm of its own on
          purpose, so a screen with one block gets no stray leading. */}
      <div className={styles.stack}>
        {/* Still `role="alert"`: it arrives after the page has rendered, when the request
            resolves, so a screen-reader user who has already moved on needs to be told. */}
        <Notice tone="error" alert>
          {error ?? 'This page needs a confirmation link from your email.'} Links work once and
          expire after 24 hours.
        </Notice>

        {resend}
      </div>
    </AuthScreen>
  );
}
