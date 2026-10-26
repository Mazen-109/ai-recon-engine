/**
 * Spec 005 T050 — starting a delayed recovery: `/sign-in/recover` (FR-033 to FR-035).
 *
 * For someone who has lost every factor and every recovery code. Reached only from the
 * second step, whose pending sign-in (an `HttpOnly` cookie this page never sees) proves the
 * password; a page opened any other way goes back to `/sign-in`.
 *
 * It explains before it acts, because the act is slow on purpose: nothing changes for seven
 * days, the owner is told by email, text and on every signed-in device, and any sign-in
 * with a factor cancels it. Starting it signs nobody in. Starting again while one is
 * pending changes nothing, and the page shows the date that was already set.
 */
import { useState } from 'react';
import type { JSX } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';
import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { formatWhen } from '../../lib/format';
import type { RecoveryStatus, SecondFactorChallenge } from '../../lib/schemas';
import { startRecovery } from '../../services/api';
import { describeProblem, problemCode } from '../../services/auth';

interface RecoverState {
  challenge?: SecondFactorChallenge;
}

export function StartRecoveryPage(): JSX.Element {
  const location = useLocation();
  const state = (location.state as RecoverState | null) ?? {};
  const [busy, setBusy] = useState(false);
  const [started, setStarted] = useState<RecoveryStatus | null>(null);
  const [ended, setEnded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (state.challenge === undefined) {
    return <Navigate to="/sign-in" replace />;
  }

  async function start(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      setStarted(await startRecovery());
    } catch (err) {
      if (problemCode(err) === 'pending_sign_in_invalid') setEnded(true);
      else setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  if (ended) {
    return (
      <AuthScreen
        title="Sign in again"
        footer={
          <p>
            <Link to="/sign-in">Back to sign in</Link>
          </p>
        }
      >
        <Notice tone="warning" alert>
          Your sign-in timed out. Enter your password again to continue.
        </Notice>
      </AuthScreen>
    );
  }

  if (started !== null) {
    return (
      <AuthScreen
        title="Recovery started"
        footer={
          <p>
            <Link to="/sign-in">Back to sign in</Link>
          </p>
        }
      >
        <div className={styles.stack}>
          <Notice tone="success">
            Recovery takes effect on {formatWhen(started.effective_at)}.
          </Notice>
          <p className={styles.prose}>
            Until then nothing changes. We have announced it to your email address, to any phone on
            the account and on every device you are signed in on. When it takes effect your second
            factors and recovery codes are removed, and you can sign in with your password and set
            them up again. If you find your factor or a recovery code before then, signing in with
            it cancels the recovery.
          </p>
        </div>
      </AuthScreen>
    );
  }

  return (
    <AuthScreen
      title="Recover your account"
      intro="For when you have lost your second factor and every recovery code."
      footer={
        <p>
          <Link to="/sign-in">Back to sign in</Link>
        </p>
      }
    >
      <div className={styles.stack}>
        <p className={styles.prose}>
          Recovery removes your second factors after 7 days, so that you can sign in with your
          password alone and set them up again. The wait is what keeps someone who only has your
          password from doing this quietly: we announce it at once and again a day before, by email,
          by text and on every device you are signed in on.
        </p>
        <p className={styles.prose}>
          Nothing changes until then. Signing in with a second factor, or the cancel link in the
          announcement, stops it.
        </p>
        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}
        <Button
          variant="primary"
          className={styles.submit}
          loading={busy}
          onClick={() => {
            void start();
          }}
        >
          Start recovery
        </Button>
      </div>
    </AuthScreen>
  );
}
