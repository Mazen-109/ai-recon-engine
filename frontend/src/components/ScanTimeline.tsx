/**
 * Spec 004 T048 — a scan's transitions, oldest first (`contracts/component-states.md` §2).
 *
 * An ordered list, because the order *is* the content: the same four states in a different
 * order are a different scan. Each item is the compact state label, the time in the
 * reader's zone, and the reason's sentence when there is one. A Running item names its
 * attempt ("Attempt 2 of 4") so a retried scan reads as one scan that tried again.
 *
 * While the scan is live, the last item is the current step (`aria-current="step"`). Once
 * it is terminal the terminal item closes the list, and nothing is drawn as pending.
 */

import type { JSX } from 'react';
import { Link } from 'react-router-dom';

import { ScanState } from './ScanState';
import { formatWhen } from '../lib/format';
import { describeScanReason, isTerminal } from '../lib/scanReasons';
import type { ScanTransition } from '../services/scans';
import styles from './ScanTimeline.module.css';

export interface ScanTimelineProps {
  transitions: ScanTransition[];
  /** 1 + the automatic retry ceiling. The server's default ceiling is 3. */
  maxAttempts?: number;
  retryOfScanId?: string | null | undefined;
  retriedByScanId?: string | null | undefined;
}

export function ScanTimeline({
  transitions,
  maxAttempts = 4,
  retryOfScanId,
  retriedByScanId,
}: ScanTimelineProps): JSX.Element {
  const last = transitions.at(-1);
  const live = last !== undefined && !isTerminal(last.to_state);

  return (
    <div className={styles.root}>
      <ol className={styles.list}>
        {transitions.map((transition, index) => {
          const current = live && index === transitions.length - 1;
          return (
            <li
              // Transitions are append-only and never reorder, so position is stable.
              key={`${transition.occurred_at}-${String(index)}`}
              className={styles.item}
              {...(current ? { 'aria-current': 'step' as const } : {})}
            >
              <ScanState state={transition.to_state} compact />
              <time className={styles.time} dateTime={transition.occurred_at}>
                {formatWhen(transition.occurred_at)}
              </time>
              {transition.to_state === 'running' && transition.attempt != null && (
                <span className={styles.attempt}>
                  Attempt {transition.attempt} of {maxAttempts}
                </span>
              )}
              {transition.reason != null && (
                <span className={styles.reason}>{describeScanReason(transition.reason)}</span>
              )}
            </li>
          );
        })}
      </ol>
      {retryOfScanId != null && (
        <p className={styles.link}>
          Retry of{' '}
          <Link to={`/scans?id=${encodeURIComponent(retryOfScanId)}`}>an earlier scan</Link>.
        </p>
      )}
      {retriedByScanId != null && (
        <p className={styles.link}>
          Retried as <Link to={`/scans?id=${encodeURIComponent(retriedByScanId)}`}>a new scan</Link>
          .
        </p>
      )}
    </div>
  );
}
