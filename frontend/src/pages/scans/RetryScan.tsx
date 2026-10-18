/**
 * Spec 004 T071 — Retry, on a Failed or Blocked scan (FR-026).
 *
 * A retry is a new scan linked to this one, never a resumption: eligibility is asked again,
 * so a basis that lapsed in the meantime refuses it with the same sentence a start would
 * get. On success the page moves to the new scan, whose timeline links back here.
 */

import { useState } from 'react';
import type { JSX } from 'react';
import { useNavigate } from 'react-router-dom';

import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { describeEligibilityReason } from '../../lib/scanReasons';
import type { ScanState } from '../../lib/scanReasons';
import { retryScan, startRefusal } from '../../services/scans';

export interface RetryScanProps {
  scanId: string;
  state: ScanState;
}

export function RetryScan({ scanId, state }: RetryScanProps): JSX.Element | null {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  if (state !== 'failed' && state !== 'blocked') return null;

  async function retry(): Promise<void> {
    setBusy(true);
    setProblem(null);
    try {
      const created = await retryScan(scanId);
      void navigate(`/scans?id=${encodeURIComponent(created.id)}`);
    } catch (error) {
      const refusal = startRefusal(error);
      setProblem(
        refusal === null
          ? 'The scan could not be retried. Please try again.'
          : refusal.rule === 'scan_already_active'
            ? 'This target already has a scan in progress, so it was not retried.'
            : describeEligibilityReason(refusal.eligibilityReason ?? 'no_authorization_basis'),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button
        variant="primary"
        loading={busy}
        onClick={() => {
          void retry();
        }}
      >
        Retry scan
      </Button>
      {problem !== null && (
        <Notice tone="error" alert>
          {problem}
        </Notice>
      )}
    </>
  );
}
