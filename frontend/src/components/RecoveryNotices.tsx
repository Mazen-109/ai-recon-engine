/**
 * Spec 005 T051 — what the shell says about recovery, on every signed-in screen.
 *
 * - **A pending delayed recovery** (FR-035): when it takes effect, and Cancel. It cannot be
 *   dismissed, only cancelled, and cancelling needs no password (FR-036): it can only keep
 *   the account's factors. Read from the second-factor overview; if that read fails, the
 *   shell says nothing rather than guess, and the email and text announcements still stand.
 * - **After a sign-in that used a recovery code, or with three or fewer left** (D10): how
 *   many remain, and where to generate more. Handed over by the second step in navigation
 *   state, and dismissible.
 * - **After a sign-in that cancelled a pending recovery** (FR-036): that it did.
 */
import { useEffect, useState } from 'react';
import type { JSX } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { Button } from './Button';
import { Notice } from './Notice';
import { formatWhen } from '../lib/format';
import type { RecoveryStatus } from '../lib/schemas';
import { describeProblem } from '../services/auth';
import { cancelMyRecovery, getOverview } from '../services/factors';
import styles from './WorkspaceShell.module.css';

/** What the second step hands the screen the user lands on (D10, FR-036). */
export interface SignedInNotice {
  recoveryCodesRemaining?: number;
  recoveryCancelled?: boolean;
}

export function RecoveryNotices(): JSX.Element | null {
  const location = useLocation();
  const handed = (location.state as SignedInNotice | null) ?? {};

  const [pending, setPending] = useState<RecoveryStatus | null>(null);
  const [cancelled, setCancelled] = useState(handed.recoveryCancelled === true);
  const [codesDismissed, setCodesDismissed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stale = false;
    getOverview()
      .then((overview) => {
        if (!stale) setPending(overview.recovery);
      })
      .catch(() => undefined);
    return () => {
      stale = true;
    };
  }, []);

  async function cancel(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      await cancelMyRecovery();
      setPending(null);
      setCancelled(true);
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  const remaining = handed.recoveryCodesRemaining;
  const showCodes = remaining !== undefined && !codesDismissed;
  if (pending === null && !cancelled && !showCodes) return null;

  return (
    <div className={styles.notices}>
      {pending !== null && (
        <Notice tone="warning">
          A recovery of your account takes effect on {formatWhen(pending.effective_at)}. Your second
          factors will be removed. If you did not start it, cancel it now.{' '}
          <Button
            loading={busy}
            onClick={() => {
              void cancel();
            }}
          >
            Cancel the recovery
          </Button>
          {error !== null && <span role="alert"> {error}</span>}
        </Notice>
      )}
      {cancelled && (
        <Notice tone="success">
          The recovery was cancelled. Your second factors are unchanged.
        </Notice>
      )}
      {showCodes && (
        <Notice tone="info">
          {remaining} recovery codes remain. <Link to="/settings/security">Generate new codes</Link>{' '}
          <Button
            onClick={() => {
              setCodesDismissed(true);
            }}
          >
            Dismiss
          </Button>
        </Notice>
      )}
    </div>
  );
}
