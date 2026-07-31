/**
 * T079 — password reset, both halves.
 *
 * With a `token` query parameter this sets a new password; without one it requests a
 * link. One route because it is one user journey, and the user arrives at the second
 * half by clicking the email — never by navigating.
 *
 * The request half always reports success, matching the server. Saying "no such
 * account" would turn this into the account-enumeration oracle FR-006 closes.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import {
  confirmPasswordReset,
  describeProblem,
  problemCode,
  requestPasswordReset,
} from '../../services/auth';

const RULES: { label: string; test: (v: string) => boolean }[] = [
  { label: 'At least 8 characters', test: (v) => v.length >= 8 },
  { label: 'An uppercase letter', test: (v) => /[A-Z]/.test(v) },
  { label: 'A lowercase letter', test: (v) => /[a-z]/.test(v) },
  { label: 'A digit', test: (v) => /[0-9]/.test(v) },
  { label: 'A symbol', test: (v) => /[^A-Za-z0-9]/.test(v) },
];

function RequestForm(): JSX.Element {
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);

  if (sent) {
    return (
      <main>
        <h1>Check your inbox</h1>
        <p>
          If that address is eligible, we have sent a reset link to <b>{email}</b>. It works once
          and expires in 1 hour.
        </p>
        <p>
          <Link to="/sign-in">Back to sign in</Link>
        </p>
      </main>
    );
  }

  return (
    <main>
      <h1>Reset your password</h1>
      <form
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
        <label htmlFor="email">Email address</label>
        <input
          id="email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => { setEmail(e.target.value); }}
          required
        />
        <button type="submit" disabled={busy}>
          {busy ? 'Sending…' : 'Send reset link'}
        </button>
      </form>
      <p>
        <Link to="/sign-in">Back to sign in</Link>
      </p>
    </main>
  );
}

function CompleteForm({ token }: { token: string }): JSX.Element {
  const navigate = useNavigate();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [breached, setBreached] = useState(false);
  const [busy, setBusy] = useState(false);

  const unmet = RULES.filter((r) => !r.test(password));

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
    <main>
      <h1>Choose a new password</h1>
      <p>Setting a new password signs you out on every device.</p>
      <form onSubmit={(e) => void onSubmit(e)} noValidate>
        <label htmlFor="new-password">New password</label>
        <input
          id="new-password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => { setPassword(e.target.value); }}
          required
          aria-describedby="reset-rules"
        />
        <ul id="reset-rules" aria-live="polite">
          {RULES.map((rule) => (
            <li key={rule.label} data-met={rule.test(password)}>
              <span aria-hidden="true">{rule.test(password) ? '✓' : '·'}</span> {rule.label}
            </li>
          ))}
        </ul>

        {error !== null && (
          <p role="alert">
            {breached
              ? 'That password meets every requirement but has appeared in a known data breach. Please choose a different one.'
              : error}
          </p>
        )}

        <button type="submit" disabled={busy || unmet.length > 0}>
          {busy ? 'Saving…' : 'Set new password'}
        </button>
      </form>
    </main>
  );
}

export function ResetPasswordPage(): JSX.Element {
  const [params] = useSearchParams();
  const token = params.get('token');
  return token ? <CompleteForm token={token} /> : <RequestForm />;
}
