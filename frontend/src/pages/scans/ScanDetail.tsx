/**
 * Spec 004 T049 — one scan, live (US1).
 *
 * Addressed as `/scans?id=…` rather than `/scans/:id`. The route table here is static
 * paths only — `route-reachability.test.ts` checks every link against it by string — and a
 * query parameter keeps the scan page one declared path that the target panel links to.
 *
 * The page polls while the scan is live and stops once it has ended (research R8). The
 * status is `ScanState`, which carries the polite live region and the one-time terminal
 * announcement, so this page adds no live region of its own.
 */

import type { JSX } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { Notice } from '../../components/Notice';
import { ScanState } from '../../components/ScanState';
import { ScanTimeline } from '../../components/ScanTimeline';
import { Skeleton } from '../../components/Skeleton';
import { formatWhen } from '../../lib/format';
import { isTerminal } from '../../lib/scanReasons';
import { useObservations } from '../../services/observations';
import type { ScanAttempt, ScanDetail as ScanDetailData } from '../../services/scans';
import { useScan } from '../../services/scans';
import { BridgeToggle } from './BridgeToggle';
import { CancelScan } from './CancelScan';
import { ObservationsList } from './ObservationsList';
import { RetryScan } from './RetryScan';
import styles from '../workspace.module.css';

export function ScanDetailPage(): JSX.Element {
  const [params] = useSearchParams();
  const scanId = params.get('id');
  const { scan, error, reload } = useScan(scanId);

  return (
    <div className={styles.page}>
      <header className={styles.pageHead}>
        <h1 className={styles.title}>{scan === null ? 'Scan' : `Scan of ${scan.target_value}`}</h1>
        <Link to="/projects" className={styles.headLink}>
          Back to projects
        </Link>
      </header>

      {scanId === null && (
        <Notice tone="error">No scan was named. Open a scan from its target.</Notice>
      )}
      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}
      {scanId !== null && error === null && scan === null && (
        <Skeleton lines={6} label="Loading scan" />
      )}
      {scan !== null && <ScanBody scan={scan} onChanged={reload} />}
    </div>
  );
}

function ScanBody({
  scan,
  onChanged,
}: {
  scan: ScanDetailData;
  onChanged: () => void;
}): JSX.Element {
  const live = !isTerminal(scan.state);
  const { observations, error: observationsError } = useObservations(scan.id, live);
  return (
    <>
      <section aria-labelledby="scan-status-heading" className={styles.panel}>
        <h2 id="scan-status-heading" className={styles.panelTitle}>
          Status
        </h2>
        <ScanState
          state={scan.state}
          reason={scan.reason}
          eligibilityReason={scan.eligibility_reason}
        />
        <div className={styles.actions}>
          <CancelScan scanId={scan.id} state={scan.state} onChanged={onChanged} />
          <RetryScan scanId={scan.id} state={scan.state} />
        </div>
        <dl className={styles.detailList}>
          <Row label="Target">
            <span className={styles.technical}>{scan.target_value}</span>
          </Row>
          <Row label="Authorized by">
            {scan.basis.form === 'ownership'
              ? 'Ownership, proved for this domain when the scan was started.'
              : 'An authorization grant in force when the scan was started.'}
          </Row>
          <Row label="Started by">{scan.created_by.display_name}</Row>
          <Row label="Requested">{formatWhen(scan.created_at)}</Row>
          <Row label="Began">{scan.started_at ? formatWhen(scan.started_at) : 'Not yet.'}</Row>
          <Row label="Ended">{scan.finished_at ? formatWhen(scan.finished_at) : 'Not yet.'}</Row>
        </dl>
      </section>

      <section aria-labelledby="scan-timeline-heading" className={styles.panel}>
        <h2 id="scan-timeline-heading" className={styles.panelTitle}>
          Timeline
        </h2>
        <ScanTimeline
          transitions={scan.transitions}
          retryOfScanId={scan.retry_of_scan_id}
          retriedByScanId={scan.retried_by_scan_id}
        />
      </section>

      <section aria-labelledby="scan-observations-heading" className={styles.panel}>
        <h2 id="scan-observations-heading" className={styles.panelTitle}>
          Observations
        </h2>
        <ObservationsList observations={observations} error={observationsError} />
      </section>

      <section aria-labelledby="scan-bridge-heading" className={styles.panel}>
        <h2 id="scan-bridge-heading" className={styles.panelTitle}>
          Proxy bridge
        </h2>
        <p className={styles.prose}>
          Route this scan&rsquo;s proxy-aware traffic through a Burp upstream you control.
        </p>
        {live ? (
          <BridgeToggle scanId={scan.id} />
        ) : (
          <p className={styles.prose}>
            This scan has ended, so a bridge set now would not change its traffic. Set one on a
            new scan instead.
          </p>
        )}
      </section>

      <section aria-labelledby="scan-attempts-heading" className={styles.panel}>
        <h2 id="scan-attempts-heading" className={styles.panelTitle}>
          Attempts
        </h2>
        {scan.attempts.length === 0 ? (
          <p className={styles.prose}>
            None. A worker has not started this scan
            {scan.state === 'queued' ? ' yet.' : ', and none will.'}
          </p>
        ) : (
          <ol className={styles.detailList}>
            {scan.attempts.map((attempt) => (
              <AttemptRow key={attempt.number} attempt={attempt} />
            ))}
          </ol>
        )}
      </section>
    </>
  );
}

const OUTCOME_WORDS: Record<NonNullable<ScanAttempt['outcome']>, string> = {
  succeeded: 'Succeeded',
  transient_error: 'Temporary failure',
  failed: 'Failed',
  blocked: 'Blocked',
  cancelled: 'Cancelled',
  lease_lost: 'Worker lost',
};

function AttemptRow({ attempt }: { attempt: ScanAttempt }): JSX.Element {
  const ran = attempt.tool_outcomes.filter((outcome) => outcome.ok).map((outcome) => outcome.tool);
  const failed = attempt.tool_outcomes
    .filter((outcome) => !outcome.ok)
    // Show why each tool failed, not just that it did. The reason is a short category code; a
    // missing one (an older scan) falls back to the bare tool name.
    .map((outcome) =>
      outcome.reason ? `${outcome.tool} (${outcome.reason.replace(/_/g, ' ')})` : outcome.tool,
    );
  return (
    <li className={styles.detailRow}>
      <span className={styles.detailLabel}>Attempt {attempt.number}</span>
      <span className={styles.detailValue}>
        {attempt.outcome == null ? 'In progress' : OUTCOME_WORDS[attempt.outcome]}, from{' '}
        {formatWhen(attempt.started_at)}
        {attempt.resolved_addresses.length > 0 && (
          <span className={styles.rowNote}>
            Resolved to{' '}
            <span className={styles.technical}>{attempt.resolved_addresses.join(', ')}</span>
          </span>
        )}
        {ran.length > 0 && (
          <span className={styles.rowNote}>
            Tools run: <span className={styles.technical}>{ran.join(', ')}</span>
          </span>
        )}
        {failed.length > 0 && (
          <span className={styles.rowNote}>
            Tools failed: <span className={styles.technical}>{failed.join(', ')}</span>
          </span>
        )}
      </span>
    </li>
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
