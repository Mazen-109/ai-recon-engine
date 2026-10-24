/**
 * Spec 005 T033 — the second step of sign-in (FR-006 to FR-015, component-states.md).
 *
 * Reached only from the password step, which hands over the challenge in navigation state.
 * The pending sign-in itself is an `HttpOnly` cookie this page never sees (research R2), so
 * a page opened any other way has nothing to complete and goes back to `/sign-in`.
 *
 * Three refusals, each with its own next step (Spec 001 FR-034):
 *
 * - **a wrong code** — one sentence for wrong, expired and replayed alike (FR-014); the
 *   field keeps focus so the next attempt is one keystroke away;
 * - **the throttle** — inputs disabled until the wait passes (FR-012);
 * - **the pending sign-in ended** — five minutes passed or it was voided, so the password
 *   is needed again; the only useful control is a link back.
 */
import { useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import type { SecondFactorChallenge } from '../../lib/schemas';
import { describeProblem, problemCode, useAuth } from '../../services/auth';

interface SecondFactorState {
  challenge?: SecondFactorChallenge;
  from?: string;
}

const CODE_ID = 'second-factor-code';

/** `Field` does not forward a ref, and the input's id is already the label's anchor. */
function focusCode(): void {
  document.getElementById(CODE_ID)?.focus();
}

type Refusal =
  | { kind: 'invalid'; message: string }
  | { kind: 'throttled'; message: string }
  | { kind: 'ended' };

export function SecondFactorPage(): JSX.Element {
  const location = useLocation();
  const navigate = useNavigate();
  const { completeSecondFactor } = useAuth();
  const state = (location.state as SecondFactorState | null) ?? {};

  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<Refusal | null>(null);

  if (state.challenge === undefined) {
    return <Navigate to="/sign-in" replace />;
  }

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    const entered = code.replace(/\s+/g, '');
    if (!/^\d{6}$/.test(entered)) {
      setRefusal({ kind: 'invalid', message: 'Enter the 6-digit code from your authenticator app.' });
      focusCode();
      return;
    }
    setBusy(true);
    setRefusal(null);
    try {
      await completeSecondFactor('totp', entered);
      void navigate(state.from ?? '/', { replace: true });
    } catch (err) {
      const reason = problemCode(err);
      if (reason === 'pending_sign_in_invalid') {
        setRefusal({ kind: 'ended' });
      } else if (reason === 'rate_limited') {
        setRefusal({ kind: 'throttled', message: describeProblem(err) });
      } else {
        setRefusal({ kind: 'invalid', message: describeProblem(err) });
        setCode('');
        focusCode();
      }
    } finally {
      setBusy(false);
    }
  }

  if (refusal?.kind === 'ended') {
    return (
      <AuthScreen title="Sign in again" footer={<Link to="/sign-in">Back to sign in</Link>}>
        <Notice tone="warning" alert>
          Your sign-in timed out. Enter your password again to continue.
        </Notice>
      </AuthScreen>
    );
  }

  const throttled = refusal?.kind === 'throttled';

  return (
    <AuthScreen
      title="Enter your code"
      intro="Open your authenticator app and enter the 6-digit code it shows for AI Recon Engine."
      footer={<Link to="/sign-in">Use a different account</Link>}
    >
      <form onSubmit={(e) => void onSubmit(e)} noValidate className={styles.stack}>
        <Field
          id={CODE_ID}
          label="Authentication code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={7}
          value={code}
          onChange={(e) => {
            setCode(e.target.value);
          }}
          disabled={throttled}
          required
          autoFocus
        />

        {refusal !== null && (
          <Notice tone="error" alert>
            {refusal.message}
          </Notice>
        )}

        <Button
          type="submit"
          variant="primary"
          className={styles.submit}
          loading={busy}
          disabled={throttled}
        >
          Verify
        </Button>
      </form>
    </AuthScreen>
  );
}
