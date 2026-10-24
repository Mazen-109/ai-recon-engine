/**
 * Spec 005 T034 — security settings: the account's second factors and recovery codes.
 *
 * Reads `GET /me/second-factors` and links to enrollment. It changes nothing itself, so it
 * needs no confirmation; the changes it links to ask for one when the server says so
 * (`Reauthenticate.tsx`).
 *
 * Phase 3 offers an authenticator app only. Replace goes through the same enrollment as
 * adding: starting a factor of a kind already held is how it is replaced (US3), and the old
 * one keeps working until the new one is proved.
 */
import { useEffect, useState } from 'react';
import type { JSX } from 'react';
import { Link } from 'react-router-dom';

import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { FACTOR_LABELS } from './factorLabels';
import { formatWhen } from '../../lib/format';
import type { SecondFactorOverview } from '../../lib/schemas';
import { describeProblem } from '../../services/auth';
import { getOverview } from '../../services/factors';
import styles from '../workspace.module.css';

export function SecurityPage(): JSX.Element {
  const [overview, setOverview] = useState<SecondFactorOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getOverview()
      .then((result) => {
        if (!cancelled) setOverview(result);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeProblem(err));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>Security</h1>
      </div>

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}

      <section aria-labelledby="factors-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="factors-heading" className={styles.panelTitle}>
            Second factor
          </h2>
        </div>
        {overview === null && error === null ? (
          <Skeleton lines={3} label="Loading your second factors" />
        ) : overview !== null && overview.factors.length === 0 ? (
          <div className={styles.stack}>
            <p className={styles.prose}>
              A second factor asks for a code from your phone after your password, so a stolen
              password alone cannot sign in.
            </p>
            {overview.enrollable.includes('totp') && (
              <p>
                <Link to="/settings/security/enroll?kind=totp" className={styles.panelLink}>
                  Add an authenticator app
                </Link>
              </p>
            )}
          </div>
        ) : overview !== null ? (
          <div className={styles.stack}>
            <dl className={styles.detailList}>
              {overview.factors.map((factor) => (
                <div key={factor.kind} className={styles.detailRow}>
                  <dt className={styles.detailLabel}>{FACTOR_LABELS[factor.kind]}</dt>
                  <dd className={styles.detailValue}>
                    Added {formatWhen(factor.proved_at)}
                    {factor.last_used_at !== null
                      ? `, last used ${formatWhen(factor.last_used_at)}`
                      : ', not used yet'}
                    {'. '}
                    <Link
                      to={`/settings/security/enroll?kind=${factor.kind}`}
                      className={styles.panelLink}
                    >
                      Replace
                    </Link>
                  </dd>
                </div>
              ))}
            </dl>
            <p className={styles.prose}>
              {overview.recovery_codes_remaining} of 10 recovery codes unused. Each signs you in
              once if you lose your authenticator.
            </p>
          </div>
        ) : null}
      </section>
    </main>
  );
}
