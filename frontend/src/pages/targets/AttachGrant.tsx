/**
 * T092a — the route out for a target that can hold no ownership challenge (US4).
 *
 * ## This is the fix for a screen that reported working software as broken
 *
 * An address or a range can never be verified — the backend refuses a challenge for one
 * with `verification_not_applicable` (FR-026). Before this component existed, the detail
 * panel said so and stopped, which left a user looking at a target marked "No
 * authorization basis" under a heading explaining that the only visible remedy did not
 * apply to it. The product was behaving correctly and the screen read as a dead end.
 *
 * So the sentence is followed by the thing that does work: attach one of the grants the
 * organization already holds. Offered for **every** kind, because a bug bounty *domain* is
 * exactly as unverifiable to a hunter who does not control its DNS — the case constitution
 * v1.1.0 was amended for — and the affordance leads with the kind that has no alternative.
 *
 * ## Only live grants are offered
 *
 * The picker lists `state=live`, because attaching an expired or revoked grant is refused
 * by the server and offering the choice would be an interface inviting a refusal. A user
 * looking for an engagement that is not in the list is told where it went rather than left
 * to conclude the product lost it.
 *
 * ## The scope check is the server's, and its refusal is shown verbatim in our words
 *
 * This screen does **not** filter the picker to grants whose scope covers this target. It
 * could — the scope entries are readable — and doing so would hide the one refusal a user
 * most needs to see: `outside_grant_scope` is the sentence that explains why a program
 * they genuinely hold does not authorize this particular asset, and a picker that silently
 * omitted the grant would leave them believing it was never recorded.
 */

import { useEffect, useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { describeLapse } from '../../lib/format';
import styles from '../workspace.module.css';
import {
  attachGrant,
  describeGrantRefusal,
  detachGrant,
  listGrants,
} from '../../services/grants';
import type { Grant } from '../../services/grants';
import { fetchTarget } from '../../services/targets';
import type { TargetDetail } from '../../services/targets';

export interface AttachGrantProps {
  projectId: string;
  target: TargetDetail;
  /** Handed the re-read target, so the panel re-renders from the server's answer. */
  onChanged: (target: TargetDetail) => void;
}

export function AttachGrant({ projectId, target, onChanged }: AttachGrantProps): JSX.Element {
  const [grants, setGrants] = useState<Grant[] | null>(null);
  const [selected, setSelected] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const attached = target.authorization_basis?.form === 'grant';

  useEffect(() => {
    let live = true;
    void listGrants({ state: 'live', limit: 100 })
      .then((page) => {
        if (live) setGrants(page.items);
      })
      .catch(() => {
        if (live) setGrants([]);
      });
    return () => {
      live = false;
    };
  }, []);

  async function reload(): Promise<void> {
    onChanged(await fetchTarget(projectId, target.id));
  }

  async function handleAttach(): Promise<void> {
    if (selected === '') return;
    setBusy(true);
    setError(null);
    try {
      await attachGrant(projectId, target.id, selected, target.version);
      await reload();
    } catch (caught) {
      setError(describeGrantRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleDetach(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      await detachGrant(projectId, target.id, target.version);
      await reload();
    } catch (caught) {
      setError(describeGrantRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h3 className={styles.groupTitle}>Authorization grant</h3>

      {target.kind !== 'domain' && !attached && (
        <p className={styles.prose}>
          This is how an address or range becomes scannable. It is not a fallback for a
          failed verification — there is no verification for this kind to fail.
        </p>
      )}

      {!attached && target.lapsed_grant && (
        // Still attached, so detaching is meaningful — and attaching a live grant replaces it.
        <>
          <p className={styles.prose}>
            {target.lapsed_grant.grant_name} is still attached, and was{' '}
            {describeLapse(target.lapsed_grant)}. It authorizes nothing now.
          </p>
          <div className={styles.actions}>
            <Button
              disabled={busy}
              onClick={() => {
                void handleDetach();
              }}
            >
              {busy ? 'Detaching…' : 'Detach grant'}
            </Button>
          </div>
        </>
      )}

      {attached ? (
        <>
          <p className={styles.prose}>
            Authorized by {target.authorization_basis?.grant_name ?? 'a recorded grant'}.
            Detaching removes the basis and this target stops being scannable immediately.
          </p>
          <div className={styles.actions}>
            <Button
              disabled={busy}
              onClick={() => {
                void handleDetach();
              }}
            >
              {busy ? 'Detaching…' : 'Detach grant'}
            </Button>
          </div>
        </>
      ) : grants === null ? (
        <p className={styles.prose}>Loading your authorizations…</p>
      ) : grants.length === 0 ? (
        <p className={styles.prose}>
          You hold no authorization that is in force. Record one on the Authorizations
          screen — a bug bounty program, an engagement, or a customer’s written permission —
          and it can then be attached here.
        </p>
      ) : (
        <>
          <div className={styles.textField}>
            <label className={styles.textLabel} htmlFor={`attach-grant-${target.id}`}>
              Attach an authorization
            </label>
            <select
              id={`attach-grant-${target.id}`}
              className={styles.textarea}
              value={selected}
              onChange={(e) => {
                setSelected(e.target.value);
              }}
              aria-describedby={`attach-grant-hint-${target.id}`}
            >
              <option value="">Choose an authorization…</option>
              {grants.map((grant) => (
                <option key={grant.id} value={grant.id}>
                  {grant.name}
                </option>
              ))}
            </select>
            <p id={`attach-grant-hint-${target.id}`} className={styles.rowNote}>
              Only authorizations that are in force are listed. Attaching is refused unless
              this target falls inside the scope that authorization declares.
            </p>
          </div>

          <div className={styles.actions}>
            <Button
              variant="primary"
              disabled={selected === '' || busy}
              onClick={() => {
                void handleAttach();
              }}
            >
              {busy ? 'Attaching…' : 'Attach authorization'}
            </Button>
          </div>
        </>
      )}

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}
    </>
  );
}
