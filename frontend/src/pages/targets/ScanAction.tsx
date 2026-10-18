/**
 * Spec 004 T049, T058 — the scan action on a target (`contracts/component-states.md` §3).
 *
 * | Target condition         | Control                                                     |
 * |--------------------------|-------------------------------------------------------------|
 * | Eligible, no active scan | **Start scan**                                              |
 * | Has an active scan       | No start button; the live label links to the scan           |
 * | Ineligible               | **Start scan** disabled, the reason beneath it, linked by   |
 * |                          | `aria-describedby` — the disabled control is never the only |
 * |                          | explanation                                                 |
 * | Request in flight        | Busy; a second press is ignored, and the `Idempotency-Key`  |
 * |                          | makes a double submit harmless anyway                       |
 * | `409` or `422`           | The reason inline, and the target is re-read, because the   |
 * |                          | condition changed under the user                            |
 *
 * **Cancel** sits beside the active scan's label (T064); see `CancelScan`.
 */

import { useEffect, useRef, useState } from 'react';
import type { JSX } from 'react';
import { Link } from 'react-router-dom';

import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { CancelScan } from '../scans/CancelScan';
import { ScanState } from '../../components/ScanState';
import { formatWhen } from '../../lib/format';
import { describeEligibilityReason, isTerminal } from '../../lib/scanReasons';
import type { ScanState as ScanStateValue } from '../../lib/scanReasons';
import { startRefusal, startScan, useScan } from '../../services/scans';
import type { TargetDetail } from '../../services/targets';
import styles from '../workspace.module.css';

export interface ScanActionProps {
  projectId: string;
  target: TargetDetail;
  /** Re-read the target: after a start, and after a refusal that says it changed. */
  onChanged: () => void;
}

/** The sentence for an ineligible target, from what the row itself can say. */
function ineligibleSentence(target: TargetDetail): string {
  if (target.status === 'retired') return describeEligibilityReason('target_retired');
  if (target.lapsed_grant?.state === 'revoked') return describeEligibilityReason('grant_revoked');
  if (target.lapsed_grant?.state === 'expired') return describeEligibilityReason('grant_expired');
  if (target.verification?.verified_at != null) {
    return describeEligibilityReason('verification_expired');
  }
  return describeEligibilityReason('no_authorization_basis');
}

export function ScanAction({ projectId, target, onChanged }: ScanActionProps): JSX.Element {
  // Derived from the target rather than `useId()`: the a11y suite requires identical
  // markup across presentations, and a generated id differs between renders.
  const headingId = `scan-action-${target.id}`;
  const reasonId = `${headingId}-reason`;
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const inFlight = useRef(false);

  async function start(): Promise<void> {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setProblem(null);
    try {
      await startScan(projectId, target.id);
    } catch (error) {
      const refusal = startRefusal(error);
      setProblem(
        refusal === null
          ? 'The scan could not be started. Please try again.'
          : refusal.rule === 'scan_already_active'
            ? 'This target already has a scan in progress.'
            : describeEligibilityReason(refusal.eligibilityReason ?? 'no_authorization_basis'),
      );
    } finally {
      inFlight.current = false;
      setBusy(false);
      onChanged();
    }
  }

  const active = target.active_scan;
  const last = target.last_scan;

  return (
    <section aria-labelledby={headingId}>
      <h3 id={headingId} className={styles.groupTitle}>
        Scans
      </h3>

      {active != null ? (
        <ActiveScan scanId={active.id} initial={active.state} onEnded={onChanged} />
      ) : (
        <div className={styles.actions}>
          <Button
            variant="primary"
            loading={busy}
            disabled={!target.scan_eligible}
            {...(!target.scan_eligible ? { 'aria-describedby': reasonId } : {})}
            onClick={() => {
              void start();
            }}
          >
            Start scan
          </Button>
          {!target.scan_eligible && (
            <p id={reasonId} className={styles.rowNote}>
              {ineligibleSentence(target)}
            </p>
          )}
        </div>
      )}

      {problem !== null && (
        <Notice tone="error" alert>
          {problem}
        </Notice>
      )}

      {last != null && (
        <p className={styles.prose}>
          Last scan:{' '}
          <Link to={`/scans?id=${encodeURIComponent(last.id)}`}>
            {lastSentence(last.state, last.finished_at)}
          </Link>
        </p>
      )}
    </section>
  );
}

/**
 * The active scan's label, live: it polls the scan while it runs, and when the scan ends it
 * asks for the target to be re-read, so the row moves on to "Last scan" by itself.
 */
function ActiveScan({
  scanId,
  initial,
  onEnded,
}: {
  scanId: string;
  initial: ScanStateValue;
  onEnded: () => void;
}): JSX.Element {
  const { scan, reload } = useScan(scanId);
  const state = scan?.state ?? initial;
  const ended = isTerminal(state);

  useEffect(() => {
    if (ended) onEnded();
  }, [ended, onEnded]);

  return (
    <div className={styles.actions}>
      <ScanState
        state={state}
        reason={scan?.reason ?? null}
        eligibilityReason={scan?.eligibility_reason ?? null}
      />
      <CancelScan scanId={scanId} state={state} onChanged={reload} />
      <Link to={`/scans?id=${encodeURIComponent(scanId)}`}>Open this scan</Link>
    </div>
  );
}

function lastSentence(state: string, finishedAt: string | null | undefined): string {
  const word = state.charAt(0).toUpperCase() + state.slice(1);
  return finishedAt ? `${word}, ${formatWhen(finishedAt)}` : word;
}
