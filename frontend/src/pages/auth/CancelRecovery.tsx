/**
 * Spec 005 T050 — cancelling a delayed recovery from its announcement: `/recovery/cancel`.
 *
 * Reached only from the link in a recovery announcement (`route-reachability.test.ts`
 * states the exemption and checks the template). It needs no password and no session
 * (FR-036): cancelling can only keep the account's factors.
 *
 * **One sentence for every outcome.** The server answers every token alike, valid,
 * unknown, used or expired, so the page cannot be used to learn whether an account has a
 * recovery pending; a missing token gets the same sentence without a request. Only a
 * failure to reach the server is told apart, because then nothing was cancelled.
 *
 * The token is redeemed through `useOncePerKey`, once per token rather than once per mount,
 * for the reason `ConfirmEmail` records.
 */
import type { JSX } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { AuthScreen } from './AuthScreen';
import styles from './auth.module.css';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { useOncePerKey } from '../../lib/useOncePerKey';
import { cancelRecoveryByLink } from '../../services/api';

const SENTENCE =
  'If a recovery was pending for this link, it is cancelled. Your second factor is unchanged.';

export function CancelRecoveryPage(): JSX.Element {
  const [params] = useSearchParams();
  const token = params.get('token');
  const cancellation = useOncePerKey(token, cancelRecoveryByLink);

  if (token !== null && cancellation.status === 'working') {
    return (
      <AuthScreen title="Cancelling the recovery">
        <Skeleton lines={2} label="Cancelling the recovery" />
      </AuthScreen>
    );
  }

  return (
    <AuthScreen
      title="Recovery"
      footer={
        <p>
          <Link to="/sign-in">Sign in</Link>
        </p>
      }
    >
      {cancellation.status === 'failed' ? (
        <Notice tone="error" alert>
          We couldn't reach the server, so nothing was cancelled. Open the link again, or sign in
          with your second factor, which also cancels it.
        </Notice>
      ) : (
        <div className={styles.stack}>
          <Notice tone="success">{SENTENCE}</Notice>
          <p className={styles.prose}>
            If you did not start that recovery, change your password: whoever did has it.
          </p>
        </div>
      )}
    </AuthScreen>
  );
}
