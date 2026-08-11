/**
 * T058 — one target, with everything FR-018 requires a reader to see without leaving (US2).
 *
 * ## The attestation is shown as stored, not as currently worded
 *
 * The statement text comes from the *record*, not from `GET /attestation-statement`. That
 * endpoint answers "what would a user affirm today"; this screen answers "what did this
 * user affirm". Rendering the live wording here would make every historical attestation
 * agree with today's copy, which is the one thing this record exists to be able to
 * contradict (FR-002, ruling D5).
 *
 * ## `raw_value` is shown beside the canonical value, always
 *
 * Not only when they differ. Research R1: a confusable name has to be displayable as typed
 * to be *reportable*, and a screen that hides the typed form whenever it looks the same as
 * the stored one hides it exactly when a homograph is doing its work.
 *
 * ## Absent is said in words, never as an empty region
 *
 * No verification, no exclusions, no note. Each is a sentence naming what is missing and,
 * where it exists, what would supply it. A blank area under a heading reads as a screen
 * that failed to load — the same failure `UnavailableCapability` exists to avoid for the
 * dashboard's panels, one screen down.
 */

import { useEffect, useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { StatusPill } from '../../components/StatusPill';
import styles from '../workspace.module.css';
import { fetchTarget } from '../../services/targets';
import type { TargetDetail as TargetDetailData } from '../../services/targets';

export interface TargetDetailProps {
  projectId: string;
  targetId: string;
  onClose: () => void;
}

export function TargetDetailPanel({
  projectId,
  targetId,
  onClose,
}: TargetDetailProps): JSX.Element {
  const [target, setTarget] = useState<TargetDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setTarget(null);
    setError(null);
    void fetchTarget(projectId, targetId)
      .then((loaded) => {
        if (live) setTarget(loaded);
      })
      .catch(() => {
        if (live) setError('That target could not be loaded. It may have been deleted.');
      });
    return () => {
      live = false;
    };
  }, [projectId, targetId]);

  return (
    <section aria-labelledby="target-detail-heading" className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 id="target-detail-heading" className={styles.panelTitle}>
          {target === null ? 'Target' : target.value}
        </h2>
        <Button onClick={onClose}>Close</Button>
      </div>

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}

      {error === null && target === null && <Skeleton lines={6} label="Loading target" />}

      {target !== null && (
        <>
          <dl className={styles.detailList}>
            <Row label="Value">
              <span className={styles.technical}>{target.value}</span>
            </Row>
            <Row label="As entered">
              {/* Always, not only when it differs — see the header. */}
              <span className={styles.technical}>{target.raw_value}</span>
            </Row>
            <Row label="Kind">{target.kind}</Row>
            <Row label="Status">
              <StatusPill
                tone={target.status === 'verification_failed' ? 'danger' : 'warning'}
                label={target.status.replace('_', ' ')}
              />
            </Row>
            <Row label="Scan eligibility">
              {target.scan_eligible ? (
                <StatusPill tone="verified" label="Scannable" />
              ) : (
                <StatusPill tone="warning" label="No authorization basis" />
              )}
            </Row>
            <Row label="Labels">
              {target.labels.length > 0 ? target.labels.join(', ') : 'None.'}
            </Row>
            <Row label="Note">{target.note ?? 'None.'}</Row>
            <Row label="Added">{formatWhen(target.created_at)}</Row>
          </dl>

          <h3 className={styles.groupTitle}>Authorization claim</h3>
          <dl className={styles.detailList}>
            <Row label="Affirmed by">{target.attestation.attested_by.id}</Row>
            <Row label="Affirmed at">{formatWhen(target.attestation.attested_at)}</Row>
            <Row label="Statement version">{target.attestation.statement_version}</Row>
          </dl>
          {/* The wording as it stood when this claim was made. A quotation, because it is
              evidence rather than instructions. */}
          <blockquote className={styles.prose}>{target.attestation.statement_text}</blockquote>

          <h3 className={styles.groupTitle}>Ownership verification</h3>
          {target.verification === null ? (
            <p className={styles.prose}>
              Not verified. Proving control of this target is how it gains an authorization
              basis; nothing has been attempted yet.
            </p>
          ) : (
            <dl className={styles.detailList}>
              <Row label="Verified at">{formatWhen(target.verification.verified_at)}</Row>
              <Row label="Expires">{formatWhen(target.verification.expires_at)}</Row>
            </dl>
          )}

          <h3 className={styles.groupTitle}>Exclusions</h3>
          <p className={styles.prose}>
            {target.exclusions.length === 0
              ? 'None. Every host inside this target is in scope, subject to its authorization basis.'
              : `${String(target.exclusions.length)} recorded.`}
          </p>
        </>
      )}
    </section>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }): JSX.Element {
  return (
    <div className={styles.detailRow}>
      <dt className={styles.detailLabel}>{label}</dt>
      <dd className={styles.detailValue}>{children}</dd>
    </div>
  );
}

/** ISO in, readable out. Null becomes a word rather than an empty cell. */
function formatWhen(value: string | null): string {
  if (value === null) return 'Never.';
  return value.slice(0, 16).replace('T', ' ');
}
