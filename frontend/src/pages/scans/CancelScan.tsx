/**
 * Spec 004 T064 — the Cancel control (`contracts/component-states.md` §3).
 *
 * **Confirmation only when Running.** A Queued scan has done nothing yet, so stopping it is
 * cheap and immediate; a Running one has started sending traffic, and stopping it is worth
 * one deliberate press. The confirmation is the shared `Dialog`, with the safe choice first
 * so it takes the initial focus and comes first in Tab order.
 *
 * A Cancelling scan has no control: the request is already in, and a second one does
 * nothing. A scan that ended while the user was deciding answers `409`, and the sentence
 * names the state it actually reached.
 */

import { useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { Notice } from '../../components/Notice';
import type { ScanState } from '../../lib/scanReasons';
import { cancelRefusal, cancelScan } from '../../services/scans';
import styles from '../workspace.module.css';

export interface CancelScanProps {
  scanId: string;
  state: ScanState;
  /** Re-read whatever shows the scan: it changed, whichever way this went. */
  onChanged: () => void;
}

export function CancelScan({ scanId, state, onChanged }: CancelScanProps): JSX.Element | null {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  if (state !== 'queued' && state !== 'running') return null;

  async function cancel(): Promise<void> {
    setBusy(true);
    setProblem(null);
    try {
      await cancelScan(scanId);
    } catch (error) {
      const ended = cancelRefusal(error);
      setProblem(
        ended === null
          ? 'The scan could not be cancelled. Please try again.'
          : `This scan had already ended (${ended}) before the cancellation arrived.`,
      );
    } finally {
      setBusy(false);
      setConfirming(false);
      onChanged();
    }
  }

  return (
    <>
      <Button
        variant="destructive"
        loading={busy && !confirming}
        onClick={() => {
          if (state === 'running') setConfirming(true);
          else void cancel();
        }}
      >
        Cancel scan
      </Button>
      {problem !== null && (
        <Notice tone="error" alert>
          {problem}
        </Notice>
      )}
      {confirming && (
        <Dialog
          titleId={`cancel-scan-${scanId}`}
          title="Cancel this running scan?"
          busy={busy}
          onCancel={() => {
            setConfirming(false);
          }}
        >
          <p className={styles.prose}>
            It stops at its next check, within a few seconds. What it has already done stays on its
            record.
          </p>
          <div className={styles.actions}>
            <Button
              onClick={() => {
                setConfirming(false);
              }}
              disabled={busy}
            >
              Keep running
            </Button>
            <Button
              variant="destructive"
              loading={busy}
              onClick={() => {
                void cancel();
              }}
            >
              Cancel scan
            </Button>
          </div>
        </Dialog>
      )}
    </>
  );
}
