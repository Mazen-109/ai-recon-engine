/**
 * T079 — password reset, both halves. Restyled at T030.
 *
 * With a `token` query parameter this sets a new password; without one it requests a
 * link. One route because it is one user journey, and the user arrives at the second
 * half by clicking the email — never by navigating.
 *
 * The request half always reports success, matching the server. Saying "no such
 * account" would turn this into the account-enumeration oracle FR-006 closes.
 *
 * ## The rules list is shared with registration, not copied from it
 *
 * This file carried its own `RULES` array, identical to `Register.tsx`'s. Two
 * hand-maintained copies of a password policy is a bug waiting for someone to tighten one
 * of them, and the restyle is the moment it would have become a *visual* drift as well —
 * these are the two screens a user is most likely to meet minutes apart. Both now render
 * `PasswordRules`, which keeps the `data-met` hooks and the `aria-live` region unchanged.
 *
 * The "signs you out on every device" line becomes the frame's `intro` — still above the
 * form, never beside the button. `reset-password.test.tsx` asserts it is present, and a
 * user deciding whether to proceed needs it before they type, not after. The frame sets it
 * in the sans register, which is the right one: it is a consequence stated in a sentence,
 * not a value to be read.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import { PasswordRules } from './PasswordRules';
import { unmetRules } from './password-policy';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import {
  confirmPasswordReset,
  describeProblem,
  problemCode,
  requestPasswordReset,
} from '../../services/auth';

function RequestForm(): JSX.Element {
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);

  if (sent) {
    return (
      <AuthScreen title="Check your inbox" footer={<Link to="/sign-in">Back to sign in</Link>}>
        <p className={styles.prose}>
          If that address is eligible, we have sent a reset link to <b>{email}</b>. It works once
          and expires in 1 hour.
        </p>
      </AuthScreen>
    );
  }

  return (
    <AuthScreen title="Reset your password" footer={<Link to="/sign-in">Back to sign in</Link>}>
      <form
        className={styles.stack}
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          setBusy(true);
          // The *server* answers identically for every address (FR-006), so there is
          // nothing to show the user either way — but the promise can still reject on a
          // transport failure or a 429, and `.finally` re-throws rather than handling it.
          // Without the `catch` that rejection is unhandled: a console error in the
          // browser, and a non-zero exit from `vitest` when a test exercises the path.
          // Swallowing it is deliberate, not laziness — surfacing it here is exactly the
          // enumeration oracle this screen is shaped to avoid.
          void requestPasswordReset(email)
            .catch(() => undefined)
            .finally(() => {
              setSent(true);
              setBusy(false);
            });
        }}
      >
        <Field
          id="email"
          label="Email address"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => { setEmail(e.target.value); }}
          required
        />
        <Button type="submit" variant="primary" className={styles.submit} loading={busy}>
          {busy ? 'Sending…' : 'Send reset link'}
        </Button>
      </form>
    </AuthScreen>
  );
}

function CompleteForm({ token }: { token: string }): JSX.Element {
  const navigate = useNavigate();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [breached, setBreached] = useState(false);
  const [busy, setBusy] = useState(false);

  const unmet = unmetRules(password);

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setBreached(false);
    try {
      await confirmPasswordReset(token, password);
      // `void`, not `await` — see the note on the same call in SignIn.tsx. react-router 7
      // returns a promise here; awaiting it would defer `finally` past this component's
      // unmount and turn a navigation rejection into a reset failure.
      void navigate('/sign-in', { replace: true });
    } catch (err) {
      setBreached(problemCode(err) === 'password_compromised');
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthScreen
      title="Choose a new password"
      intro="Setting a new password signs you out on every device."
    >
      <form onSubmit={(e) => void onSubmit(e)} noValidate className={styles.stack}>
        <Field
          id="new-password"
          label="New password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => { setPassword(e.target.value); }}
          required
          hint={<PasswordRules password={password} />}
        />

        {error !== null && (
          <Notice tone="error" alert>
            {breached
              ? 'That password meets every requirement but has appeared in a known data breach. Please choose a different one.'
              : error}
          </Notice>
        )}

        <Button
          type="submit"
          variant="primary"
          className={styles.submit}
          loading={busy}
          disabled={unmet.length > 0}
        >
          {busy ? 'Saving…' : 'Set new password'}
        </Button>
      </form>
    </AuthScreen>
  );
}

export function ResetPasswordPage(): JSX.Element {
  const [params] = useSearchParams();
  const token = params.get('token');
  return token ? <CompleteForm token={token} /> : <RequestForm />;
}
