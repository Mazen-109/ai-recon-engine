/**
 * T079 — account creation. Restyled at T028.
 *
 * The password field shows all four composition requirements up front and ticks them
 * off as they are met. Revealing them only on failure means a user meets three rules,
 * gets rejected for the fourth, and guesses — which is how people arrive at
 * `Password1!`, the exact shape this policy is weakest against.
 *
 * A breached-password rejection is rendered distinctly from a format rejection: the
 * user's password *does* satisfy every stated rule, so "invalid password" would read
 * as a bug.
 *
 * ## The rules list moves into the field, not beside it
 *
 * It was already the password input's `aria-describedby` target, so `Field`'s `hint` slot
 * is where it belonged all along — the wiring it had by hand is now the wiring the
 * primitive generates. Three things about that list are behaviour rather than styling and
 * survive unchanged:
 *
 * - `data-met` on each `<li>`, which `auth.test.tsx` reads to assert the ticking;
 * - `aria-live="polite"`, so a screen-reader user hears a requirement satisfied as they
 *   type instead of discovering it at submit;
 * - the description link from the input, now via the id `Field` derives.
 *
 * The tick itself is a glyph swap — a check against a dot — with colour reinforcing it
 * rather than carrying it (FR-005). The `✓`/`·` characters it replaces were already
 * `aria-hidden`; the glyphs are too, so nothing announces twice.
 *
 * `auth.test.tsx` asserts over **every** `listitem` on this screen, so the page may not
 * grow a second list. The footer stays a paragraph for that reason as much as any other.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import { PasswordRules } from './PasswordRules';
import { unmetRules } from './password-policy';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { describeProblem, problemCode, register } from '../../services/auth';

export function RegisterPage(): JSX.Element {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [breached, setBreached] = useState(false);
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);

  const canSubmit = email.length > 0 && unmetRules(password).length === 0 && !busy;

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
      <AuthScreen
        title="Check your inbox"
        footer={<Link to="/sign-in">Back to sign in</Link>}
      >
        <p className={styles.prose}>
          If that address is eligible, we have sent a confirmation link to <b>{email}</b>. The
          link works once and expires in 24 hours.
        </p>
      </AuthScreen>
    );
  }

  return (
    <AuthScreen
      title="Create an account"
      footer={
        <p>
          Already have an account? <Link to="/sign-in">Sign in</Link>
        </p>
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

        {/* `disabled={!canSubmit}` rather than `loading={busy}`: `canSubmit` already folds
            `busy` in along with the email and the rules, and passing both would let the two
            disagree about which one made the control inert. */}
        <Button
          type="submit"
          variant="primary"
          className={styles.submit}
          disabled={!canSubmit}
        >
          {busy ? 'Creating account…' : 'Create account'}
        </Button>
      </form>
    </AuthScreen>
  );
}
