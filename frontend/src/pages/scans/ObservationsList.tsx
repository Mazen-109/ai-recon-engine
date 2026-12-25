/**
 * Spec 006 T032 — the observations a recon scan stored (US1 read side).
 *
 * Presentational: it is handed the rows and renders them, so it is trivially testable and
 * the fetching lives in `useObservations`. Each row carries its provenance — the producing
 * tool and the authorization basis in force at dispatch — because that is the question an
 * observation exists to answer without a join back to the scan (constitution Principle II).
 *
 * The full offensive workspace (filtering, evidence, grouping) is Spec 007; this is the
 * minimal list that proves stored findings reach the UI.
 */

import type { JSX } from 'react';

import { cx } from '../../lib/ui';
import { summarize } from '../../services/observations';
import type { Observation, ObservationKind } from '../../services/observations';
import styles from '../workspace.module.css';

const KIND_WORDS: Record<ObservationKind, string> = {
  asset: 'Asset',
  host: 'Host',
  dns_record: 'DNS record',
  technology: 'Technology',
  open_port: 'Open port',
  web_finding: 'Web finding',
  other: 'Other',
};

const BASIS_WORDS: Record<Observation['basis'], string> = {
  ownership: 'Ownership',
  grant: 'Grant',
};

export interface ObservationsListProps {
  observations: Observation[] | null;
  error: string | null;
}

export function ObservationsList({ observations, error }: ObservationsListProps): JSX.Element {
  if (error !== null) {
    return <p className={styles.prose}>{error}</p>;
  }
  if (observations === null) {
    return <p className={styles.prose}>Loading observations…</p>;
  }
  if (observations.length === 0) {
    return (
      <p className={styles.prose}>None yet. A scan writes observations as its tools complete.</p>
    );
  }
  return (
    <ul className={styles.detailList}>
      {observations.map((observation) => (
        <li key={observation.id} className={styles.detailRow}>
          <span className={styles.detailLabel}>
            {KIND_WORDS[observation.kind]}
            <span className={styles.rowNote}>
              {observation.tool} · {BASIS_WORDS[observation.basis]}
            </span>
          </span>
          <span className={cx(styles.detailValue, styles.technical)}>{summarize(observation)}</span>
        </li>
      ))}
    </ul>
  );
}
