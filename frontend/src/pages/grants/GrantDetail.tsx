/**
 * T091 — one authorization, its enforced scope, and the button that ends it (US4).
 *
 * ## The two scopes are drawn differently on purpose
 *
 * `scope` is a list of entries that decide whether a target may be attached.
 * `scope_statement` is a quotation from the program page and decides nothing. Rendering
 * them as two similar blocks would be the visual claim that they are two similar things —
 * so the entries are a technical list under a heading that says what they do, and the
 * statement is a `blockquote`, the same treatment the attestation's wording gets on a
 * target for the same reason: it is evidence, not instructions.
 *
 * ## Revocation is confirmed by count, not by typing
 *
 * `ConfirmDelete` exists and is deliberately not used. It asks the user to retype a name,
 * which is right for the one irreversible action in the product; revoking a grant deletes
 * nothing — the record survives, and a mistaken revocation is fixed by recording the
 * engagement again. What it *does* do is make every attached target ineligible at once,
 * with no grace period, so the confirmation states that number and asks once.
 */

import { useEffect, useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { StatusPill } from '../../components/StatusPill';
import { formatWhen } from '../../lib/format';
import styles from '../workspace.module.css';
import {
  describeGrantKind,
  describeGrantRefusal,
  describeGrantState,
  fetchGrant,
  revokeGrant,
} from '../../services/grants';
import type { GrantDetail as GrantDetailData } from '../../services/grants';

export interface GrantDetailProps {
  grantId: string;
  onClose: () => void;
  /** Called after a successful revocation so the list can re-read. */
  onRevoked?: () => void;
}

export function GrantDetailPanel({ grantId, onClose, onRevoked }: GrantDetailProps): JSX.Element {
  const [grant, setGrant] = useState<GrantDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    setGrant(null);
    setError(null);
    setConfirming(false);
    void fetchGrant(grantId)
      .then((loaded) => {
        if (live) setGrant(loaded);
      })
      .catch(() => {
        if (live) setError('That authorization could not be loaded. It may have been deleted.');
      });
    return () => {
      live = false;
    };
  }, [grantId]);

  async function handleRevoke(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      await revokeGrant(grantId);
      setGrant(await fetchGrant(grantId));
      setConfirming(false);
      onRevoked?.();
    } catch (caught) {
      setError(describeGrantRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="grant-detail-heading" className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 id="grant-detail-heading" className={styles.panelTitle}>
          {grant === null ? 'Authorization' : grant.name}
        </h2>
        <Button onClick={onClose}>Close</Button>
      </div>

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}

      {error === null && grant === null && <Skeleton lines={6} label="Loading authorization" />}

      {grant !== null && (
        <>
          <dl className={styles.detailList}>
            <Row label="Kind">{describeGrantKind(grant.kind)}</Row>
            <Row label="State">
              <StatusPill {...describeGrantState(grant.state)} />
            </Row>
            <Row label="In force from">{formatWhen(grant.effective_from)}</Row>
            <Row label="Expires">{formatWhen(grant.expires_at)}</Row>
            {/* "Revoked at" rather than "Revoked": the state pill above already answers
                the yes/no, and two controls answering it in the same words make the row a
                second, weaker source for a fact that has one. This one answers *when*. */}
            <Row label="Revoked at">
              {grant.revoked_at === null || grant.revoked_at === undefined
                ? 'Never.'
                : formatWhen(grant.revoked_at)}
            </Row>
            <Row label="Evidence">
              <span className={styles.technical}>{grant.evidence.ref}</span>
              <p className={styles.rowNote}>
                {grant.evidence.kind === 'url'
                  ? 'A page on the web, as published.'
                  : 'A document reference, as filed.'}
              </p>
            </Row>
            <Row label="Targets attached">
              {grant.attached_target_count === 0
                ? 'None. Attach the targets this covers from each target’s detail panel.'
                : `${String(grant.attached_target_count)}.`}
            </Row>
          </dl>

          <h3 className={styles.groupTitle}>In scope</h3>
          <p className={styles.prose}>
            These entries decide what may be attached. A target outside every one of them is
            refused, and a host outside them is never scannable under this authorization.
          </p>
          <ul className={styles.stack} aria-label="Scope entries">
            {grant.scope.map((entry) => (
              <li key={entry.id}>
                <span className={styles.technical}>{entry.value}</span>
                <p className={styles.rowNote}>{entry.kind}</p>
              </li>
            ))}
          </ul>

          <h3 className={styles.groupTitle}>Scope as published</h3>
          {grant.scope_statement === null || grant.scope_statement === undefined ? (
            <p className={styles.prose}>
              None recorded. This is optional context quoted from the program; the entries
              above are what is enforced.
            </p>
          ) : (
            /* A quotation, because it is evidence rather than instructions — the same
               treatment a target's attestation wording gets. */
            <blockquote className={styles.prose}>{grant.scope_statement}</blockquote>
          )}

          <h3 className={styles.groupTitle}>Out of scope</h3>
          <p className={styles.prose}>
            {grant.exclusions.length === 0
              ? 'Nothing carved out. A program’s published out-of-scope list belongs here rather than copied onto every target it covers.'
              : `${String(grant.exclusions.length)} recorded.`}
          </p>

          {grant.state !== 'revoked' && (
            <div className={styles.actions}>
              {confirming ? (
                <>
                  <Notice tone="warning" alert>
                    {grant.attached_target_count === 0
                      ? 'Revoking keeps the record and withdraws the authorization. Nothing is attached, so nothing loses eligibility.'
                      : `Revoking makes ${String(grant.attached_target_count)} attached ${
                          grant.attached_target_count === 1 ? 'target' : 'targets'
                        } scan-ineligible immediately, with no grace period. The record of what this authorized is kept.`}
                  </Notice>
                  <Button
                    variant="destructive"
                    disabled={busy}
                    onClick={() => {
                      void handleRevoke();
                    }}
                  >
                    {busy ? 'Revoking…' : 'Revoke authorization'}
                  </Button>
                  <Button
                    onClick={() => {
                      setConfirming(false);
                    }}
                  >
                    Keep it
                  </Button>
                </>
              ) : (
                <Button
                  onClick={() => {
                    setConfirming(true);
                  }}
                >
                  Revoke authorization
                </Button>
              )}
            </div>
          )}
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
