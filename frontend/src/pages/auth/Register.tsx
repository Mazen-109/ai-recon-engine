/**
 * T079 — account creation.
 *
 * The password field shows all four composition requirements up front and ticks them
 * off as they are met. Revealing them only on failure means a user meets three rules,
 * gets rejected for the fourth, and guesses — which is how people arrive at
 * `Password1!`, the exact shape this policy is weakest against.
 *
 * A breached-password rejection is rendered distinctly from a format rejection: the
 * user's password *does* satisfy every stated rule, so "invalid password" would read
 * as a bug.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link } from 'react-router-dom';

import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { describeProblem, problemCode, register } from '../../services/auth';

import styles from './auth.module.css';

interface Rule {
  label: string;
  test: (value: string) => boolean;
}

const RULES: Rule[] = [
  { label: 'At least 8 characters', test: (v) => v.length >= 8 },
  { label: 'An uppercase letter', test: (v) => /[A-Z]/.test(v) },
  { label: 'A lowercase letter', test: (v) => /[a-z]/.test(v) },
  { label: 'A digit', test: (v) => /[0-9]/.test(v) },
  { label: 'A symbol', test: (v) => /[^A-Za-z0-9]/.test(v) },
];

export function RegisterPage(): JSX.Element {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [breached, setBreached] = useState(false);
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);

  const unmet = RULES.filter((r) => !r.test(password));
  const canSubmit = email.length > 0 && unmet.length === 0 && !busy;

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setBreached(false);
    try {
      await register({ email, password });
      setSent(true);
    } catch (err) {
      setBreached(problemCode(err) === 'password_compromised');
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  if (sent) {
    // Deliberately the same confirmation whether or not the address was already
    // registered — the server says nothing either way, and neither does this.
    return (
      <main className={styles.screen}>
        <div className={styles.card}>
          <h1 className={styles.title}>Check your inbox</h1>
          <p className={styles.lede}>
            If that address is eligible, we have sent a confirmation link to <b>{email}</b>. The
            link works once and expires in 24 hours.
          </p>
          <div className={styles.footer}>
            <Link to="/sign-in">Back to sign in</Link>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className={styles.screen}>
      <div className={styles.card}>
        <h1 className={styles.title}>Create an account</h1>
        <form className={styles.form} onSubmit={(e) => void onSubmit(e)} noValidate>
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
            autoComplete="new-password"
            value={password}
            onChange={(e) => { setPassword(e.target.value); }}
            required
            aria-describedby="password-rules"
          />

          <ul className={styles.rules} id="password-rules" aria-live="polite">
            {RULES.map((rule) => {
              const met = rule.test(password);
              return (
                <li key={rule.label} data-met={met}>
                  <span aria-hidden="true">{met ? '✓' : '·'}</span> {rule.label}
                </li>
              );
            })}
          </ul>

          {error !== null && (
            <p className={styles.alert} role="alert">
              {breached
                ? 'That password meets every requirement but has appeared in a known data breach. Please choose a different one.'
                : error}
            </p>
          )}

          <Button
            type="submit"
            variant="primary"
            className={styles.submit}
            disabled={!canSubmit}
          >
            {busy ? 'Creating account…' : 'Create account'}
          </Button>
        </form>

        <div className={styles.footer}>
          <span>
            Already have an account? <Link to="/sign-in">Sign in</Link>
          </span>
        </div>
      </div>
    </main>
  );
}
