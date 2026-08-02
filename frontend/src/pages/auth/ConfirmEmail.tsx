/**
 * T079 — the confirmation landing page.
 *
 * The link is single-use, so the *expected* failure here is a user opening it twice or
 * after 24 hours. The server cannot distinguish expired from consumed from unknown —
 * deliberately, so the endpoint cannot be used to probe which tokens existed — which
 * means this page must offer the one recovery that works for all three: request a new
 * link.
 */

import { useEffect, useState } from 'react';
import type { JSX } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { confirmEmail, describeProblem, resendConfirmation } from '../../services/auth';

type Status = 'working' | 'confirmed' | 'failed' | 'missing';

export function ConfirmEmailPage(): JSX.Element {
  const [params] = useSearchParams();
  const token = params.get('token');

  const [status, setStatus] = useState<Status>(token ? 'working' : 'missing');
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState('');
  const [resent, setResent] = useState(false);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    confirmEmail(token)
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
      <main>
        <h1>Confirming your email…</h1>
      </main>
    );
  }

  if (status === 'confirmed') {
    return (
      <main>
        <h1>Email confirmed</h1>
        <p>Your account is active.</p>
        <p>
          <Link to="/sign-in">Sign in</Link>
        </p>
      </main>
    );
  }

  return (
    <main>
      <h1>That link did not work</h1>
      <p role="alert">
        {error ?? 'This page needs a confirmation link from your email.'} Links work once and
        expire after 24 hours.
      </p>

      {resent ? (
        <p>If that address is eligible, a new link is on its way.</p>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void resendConfirmation(email).then(() => { setResent(true); });
          }}
        >
          <label htmlFor="email">Send a new link to</label>
          <input
            id="email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => { setEmail(e.target.value); }}
            required
          />
          <button type="submit">Send a new link</button>
        </form>
      )}
    </main>
  );
}
