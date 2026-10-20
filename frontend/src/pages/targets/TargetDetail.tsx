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
 *
 * ## An address or range is offered a grant, not shown a failed verification
 *
 * T092a, US3 AS7, FR-026. These two kinds can never hold an ownership challenge — the
 * backend refuses one with `verification_not_applicable` — so this screen states that as
 * *not applicable* and names the path that does work, which is attaching an authorization
 * grant. Rendering it as a missing or failed proof would tell a user the product is broken
 * at the exact moment it is working correctly, and would send them to re-attempt the one
 * thing that cannot succeed.
 */

import { useCallback, useEffect, useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { StatusPill } from '../../components/StatusPill';
import { describeEligibility, describeLapse, describeTargetStatus } from '../../lib/format';
import styles from '../workspace.module.css';
import { AttachGrant } from './AttachGrant';
import { Exclusions } from './Exclusions';
import { ScanAction } from './ScanAction';
import { ScanHistory } from '../scans/ScanHistory';
import { TargetLifecycle } from './TargetLifecycle';
import { fetchTarget } from '../../services/targets';
import type { TargetDetail as TargetDetailData } from '../../services/targets';

export interface TargetDetailProps {
  projectId: string;
  targetId: string;
  onClose: () => void;
  /**
   * T075. Offered only for a domain that is not currently verified — FR-026 is explicit
   * that an address or range is never *offered* an ownership challenge, and offering one
   * that answers `409 verification_not_applicable` would be the same failure as showing
   * such a target as failing verification.
   */
  onVerify?: (target: TargetDetailData) => void;
  /** T092a. Called after a grant is attached or detached, so the list can re-read. */
  onBasisChanged?: () => void;
}

export function TargetDetailPanel({
  projectId,
  targetId,
  onClose,
  onVerify,
  onBasisChanged,
}: TargetDetailProps): JSX.Element {
  const [target, setTarget] = useState<TargetDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Bumped when the scan action starts or cancels a scan, so the history beneath it shows it.
  const [scansChanged, setScansChanged] = useState(0);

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

  /** Re-read in place, without the skeleton: the scan action's state changed under it. */
  const refresh = useCallback(() => {
    setScansChanged((count) => count + 1);
    void fetchTarget(projectId, targetId)
      .then(setTarget)
      .catch(() => undefined);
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
            {target.kind === 'range' && (
              <Row label="Addresses">{describeAddressCount(target.address_count)}</Row>
            )}
            <Row label="Status">
              {/* Shared with the list rather than spelled again here. The inline ternary
                  this replaces was correct only while `verified` was unreachable, and drew
                  a verified target as a warning the moment US3 made it reachable. */}
              <StatusPill {...describeTargetStatus(target.status)} />
            </Row>
            <Row label="Scan eligibility">
              <StatusPill {...describeEligibility(target)} />
            </Row>
            <Row label="Authorized by">
              {/* FR-044 — which basis, and when it stops. Null is the answer for
                  everything creation can produce, and it is said in a sentence that names
                  the two things that would change it. */}
              {target.authorization_basis === null && target.lapsed_grant ? (
                // Named, because "it was revoked" is a different next step from "there never
                // was one" — and the resolver already says which (quickstart Scenario 6).
                <>
                  Nothing in force. {target.lapsed_grant.grant_name} is still attached, and was{' '}
                  {describeLapse(target.lapsed_grant)}.
                  <p className={styles.rowNote}>
                    {/* Only a domain can hold an ownership proof (FR-026). */}A grant that is no
                    longer in force authorizes nothing. Attach one that is
                    {target.kind === 'domain' ? ', or prove ownership.' : '.'}
                  </p>
                </>
              ) : target.authorization_basis === null ? (
                'Nothing. An affirmed claim is not an authorization — prove ownership, or attach a grant.'
              ) : target.authorization_basis.form === 'ownership' ? (
                <>
                  Ownership, proved for this domain.
                  <p className={styles.rowNote}>
                    {expiryNote(target.authorization_basis.expires_at)}
                  </p>
                </>
              ) : (
                <>
                  {target.authorization_basis.grant_name ?? 'An authorization grant'}
                  <p className={styles.rowNote}>
                    Grant. {expiryNote(target.authorization_basis.expires_at)}
                  </p>
                </>
              )}
            </Row>
            <Row label="Labels">
              {target.labels.length > 0 ? target.labels.join(', ') : 'None.'}
            </Row>
            <Row label="Note">{target.note ?? 'None.'}</Row>
            <Row label="Added">{formatWhen(target.created_at)}</Row>
          </dl>

          {/* Spec 004. Directly under the facts that decide it — the status, the
              eligibility and the basis — and above the record of how it was claimed. */}
          <ScanAction projectId={projectId} target={target} onChanged={refresh} />

          {/* Spec 004 T078, US5 AS1 — every scan of this target, retired or not. */}
          <ScanHistory
            scope={{ kind: 'target', projectId, targetId: target.id }}
            heading="Scan history"
            headingLevel={3}
            filterParam="target_scans"
            refreshToken={scansChanged}
          />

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
          {target.kind !== 'domain' ? (
            /* FR-026. Not "verification failed" and not an empty region: this target was
               never offered a proof, so reporting either would be reporting a failure at
               something it cannot attempt. What it needs is the other basis, and T092a
               puts that route out immediately below rather than leaving the sentence to
               be the whole of the help. */
            <p className={styles.prose}>
              Not applicable. Ownership challenges are for domains; an address or range reaches
              scan-eligibility through an authorization grant.
            </p>
          ) : target.verification === null ? (
            <p className={styles.prose}>
              Not verified. Proving control of this target is how it gains an authorization basis;
              nothing has been attempted yet.
            </p>
          ) : (
            <dl className={styles.detailList}>
              <Row label="Verified at">{formatWhen(target.verification.verified_at)}</Row>
              <Row label="Expires">{formatWhen(target.verification.expires_at)}</Row>
            </dl>
          )}

          {target.kind === 'domain' && onVerify !== undefined && (
            <div className={styles.actions}>
              <Button
                variant="primary"
                onClick={() => {
                  onVerify(target);
                }}
              >
                {target.scan_eligible ? 'Verify again' : 'Verify ownership'}
              </Button>
            </div>
          )}

          <AttachGrant
            projectId={projectId}
            target={target}
            onChanged={(updated) => {
              setTarget(updated);
              onBasisChanged?.();
            }}
          />

          <Exclusions
            owner={{ level: 'target', projectId, targetId: target.id }}
            exclusions={target.exclusions}
            onChanged={(exclusions) => {
              // Both the list and the count come off this one array, so a screen that
              // showed "3 exclusions" beside two rows is not a state this can reach.
              setTarget({ ...target, exclusions, exclusion_count: exclusions.length });
              onBasisChanged?.();
            }}
          />

          {/* T114. Last on the panel, below everything a reader consults before deciding:
              the value, the claim, the basis and the carve-outs. An edit form above them
              would put the controls that change the row in front of the evidence for
              whether it should be changed. */}
          <TargetLifecycle
            projectId={projectId}
            target={target}
            onChanged={(updated) => {
              setTarget(updated);
              onBasisChanged?.();
            }}
            onDeleted={() => {
              onBasisChanged?.();
              onClose();
            }}
          />
        </>
      )}
    </section>
  );
}

/** An expiry as a sentence. A basis with no end date is a defect, so it is named as one. */
function expiryNote(expires: string | null | undefined): string {
  if (expires === null || expires === undefined) return 'No expiry recorded.';
  return `Expires ${formatWhen(expires)}`;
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

/**
 * T121 — a range's size, and the sentence an IPv6 range gets instead of a number.
 *
 * The null case is the whole reason this is a function rather than an interpolation. An
 * IPv6 range has no count by design (research R8): the API sends null because a /48 holds
 * 1.2e24 addresses, which is a true number that no client can render usefully and that
 * invites comparison with an IPv4 /24's `256` — one is a work queue, the other is a
 * set-membership question. Drawing a blank cell there would read as data we failed to
 * load. The dash-and-explanation says which of the two it is.
 *
 * Grouped by thousands, because the number's only job is to make `/24` and `/22` visibly
 * different at a glance and four unseparated digits do not.
 */
function describeAddressCount(count: number | null | undefined): string {
  if (count === null || count === undefined) {
    return 'Not enumerated — an IPv6 range is matched by containment.';
  }
  return `${count.toLocaleString('en-US')} addresses`;
}
