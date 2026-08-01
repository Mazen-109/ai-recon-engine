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

import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { confirmEmail, describeProblem, resendConfirmation } from '../../services/auth';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';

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
    return <AuthScreen title="Confirming your email…" />;
  }

  if (status === 'confirmed') {
    return (
      <AuthScreen
        title="Email confirmed"
        lede="Your account is active."
        footer={<Link to="/sign-in">Sign in</Link>}
      />
    );
  }

  return (
    <AuthScreen title="That link did not work">
      <p className={styles.alert} role="alert">
        {error ?? 'This page needs a confirmation link from your email.'} Links work once and
        expire after 24 hours.
      </p>

      {resent ? (
        <p className={styles.lede}>If that address is eligible, a new link is on its way.</p>
      ) : (
        <form
          className={styles.form}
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
    </AuthScreen>
  );
}
