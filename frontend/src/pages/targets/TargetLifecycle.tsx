/**
 * T114 — correcting, retiring, restoring and removing a target (US6, FR-030 to FR-034).
 *
 * ## Three actions with three different weights, drawn three different ways
 *
 * Saving a correction is ordinary and is a form. Retiring is reversible and is a plain
 * button beside a sentence saying what comes back. Deleting is neither, and goes through
 * `ConfirmDelete` with the target's value typed out — FR-032 requires an explicit
 * confirmation, and the failure it guards against is not "didn't know delete deletes" but
 * "deleted the wrong row". Drawing all three the same way would leave the user's care
 * budget spread evenly over three acts that deserve none, some, and all of it.
 *
 * ## The version travels with every write, and a conflict is not a validation error
 *
 * Each mutation carries the `version` this screen last read (FR-034). When somebody else
 * has written in the meantime, the server answers `409 version_conflict` and this screen
 * says so *and offers the reload* — because the user's next act is always the same one and
 * making them find it is making them re-derive the fix. Nothing local is discarded until
 * they choose to reload: the edits they typed are still the edits they meant.
 *
 * ## Changing the value is announced before it is made, not explained after
 *
 * FR-025 discards the ownership proof on a value change, and the backend detaches an
 * authorization grant for the same reason — the scope check was made against a value that
 * would no longer exist. Both are consequences a user cannot guess from a text field, so
 * the field says so while the target actually has a basis to lose. A screen that reported
 * it afterwards would be telling somebody they had just undone a DNS round trip.
 *
 * ## Retire and restore are one button, not two
 *
 * The state decides which. Two buttons would mean one of them is always inert, and an
 * inert destructive-adjacent control is a thing people click to find out what it does.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { Button } from '../../components/Button';
import { ConfirmDelete } from '../../components/ConfirmDelete';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import styles from '../workspace.module.css';
import {
  TARGET_VALUE_MAX,
  deleteTarget,
  describeRefusal,
  editTarget,
  fetchTarget,
  refusalRule,
  restoreTarget,
  retireTarget,
} from '../../services/targets';
import type { TargetDetail } from '../../services/targets';

export interface TargetLifecycleProps {
  projectId: string;
  target: TargetDetail;
  /** Handed the re-read target, so the panel above renders the server's answer. */
  onChanged: (target: TargetDetail) => void;
  /** The row is gone; the panel has nothing left to show. */
  onDeleted: () => void;
}

export function TargetLifecycle({
  projectId,
  target,
  onChanged,
  onDeleted,
}: TargetLifecycleProps): JSX.Element {
  const [value, setValue] = useState(target.value);
  // Comma separated, matching the add form. The server trims, drops blanks and collapses
  // duplicates before it counts, so a trailing comma is not a seventeenth label and a
  // user is never told they have more labels than they typed.
  const [labels, setLabels] = useState(target.labels.join(', '));
  const [note, setNote] = useState(target.note ?? '');

  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const retired = target.status === 'retired';
  const hasBasis = target.authorization_basis !== null;

  /**
   * Every write goes through here, so the conflict case cannot be handled on three routes
   * out of four — the failure that would leave one action silently overwriting somebody
   * else's edit while the other three refused.
   */
  async function run(operation: () => Promise<void>): Promise<void> {
    setBusy(true);
    setError(null);
    setStale(false);
    try {
      await operation();
    } catch (caught) {
      setError(describeRefusal(caught));
      setStale(refusalRule(caught) === 'version_conflict');
    } finally {
      setBusy(false);
    }
  }

  async function reload(): Promise<void> {
    const fresh = await fetchTarget(projectId, target.id);
    setValue(fresh.value);
    setLabels(fresh.labels.join(', '));
    setNote(fresh.note ?? '');
    setStale(false);
    setError(null);
    onChanged(fresh);
  }

  function handleSave(event: FormEvent): void {
    event.preventDefault();
    void run(async () => {
      onChanged(
        await editTarget(projectId, target.id, target.version, {
          value: value.trim(),
          note: note.trim() === '' ? null : note.trim(),
          labels: labels
            .split(',')
            .map((label) => label.trim())
            .filter((label) => label.length > 0),
        }),
      );
    });
  }

  function handleRetirement(): void {
    void run(async () => {
      const changed = retired
        ? await restoreTarget(projectId, target.id, target.version)
        : await retireTarget(projectId, target.id, target.version);
      // Re-read rather than merging the row response: retirement answers with a `Target`,
      // and this panel renders a `TargetDetail`. Patching the fields they share would
      // leave the attestation and the exclusions describing the state before the write.
      onChanged(await fetchTarget(projectId, changed.id));
    });
  }

  function handleDelete(): void {
    void run(async () => {
      await deleteTarget(projectId, target.id, target.version);
      setConfirming(false);
      onDeleted();
    });
  }

  return (
    <>
      <h3 className={styles.groupTitle}>Edit</h3>

      <form onSubmit={handleSave} className={styles.stack}>
        <Field
          id="edit-target-value"
          label="Value"
          value={value}
          maxLength={TARGET_VALUE_MAX}
          onChange={(event) => {
            setValue(event.target.value);
          }}
          hint={
            hasBasis
              ? 'Changing this discards the authorization basis below — an ownership proof is bound to the name it proved, and a grant’s scope was checked against the old value. Casing and a trailing dot are the same value, so re-saving one of those costs nothing.'
              : 'Validated by the same rules as a new target. Casing, a trailing dot and an internationalized spelling are all the same value.'
          }
        />

        <Field
          id="edit-target-labels"
          label="Labels"
          value={labels}
          onChange={(event) => {
            setLabels(event.target.value);
          }}
          hint="Comma separated. The list filters on these exactly."
        />

        <Field
          id="edit-target-note"
          label="Note"
          value={note}
          maxLength={2000}
          onChange={(event) => {
            setNote(event.target.value);
          }}
          hint="Free text, for whoever reads this row next. Clearing it removes it."
        />

        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}

        <div className={styles.actions}>
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? 'Saving…' : 'Save changes'}
          </Button>
          {/* Offered only after a conflict. A reload button that is always present invites
              a user to discard their own typing for no reason; one that appears with the
              sentence explaining why is the answer to the thing that just happened. */}
          {stale && (
            <Button
              type="button"
              disabled={busy}
              onClick={() => {
                void reload();
              }}
            >
              Reload this target
            </Button>
          )}
        </div>
      </form>

      <h3 className={styles.groupTitle}>Lifecycle</h3>

      <p className={styles.prose}>
        {retired
          ? 'Retired. It is out of the default list and cannot be scanned, and its value is free for another target to use. Restoring returns it to the status it held before — unless its ownership proof expired in the meantime, in which case it comes back unverified.'
          : 'Retiring takes this out of the default list and out of scan eligibility, and frees its value for re-use in this project. Nothing is destroyed and it can be restored.'}
      </p>

      <div className={styles.actions}>
        <Button type="button" disabled={busy} onClick={handleRetirement}>
          {retired ? 'Restore this target' : 'Retire this target'}
        </Button>
        <Button
          type="button"
          variant="destructive"
          disabled={busy}
          onClick={() => {
            setConfirming(true);
          }}
        >
          Delete permanently
        </Button>
      </div>

      {confirming && (
        <ConfirmDelete
          subject={target.value}
          noun="target"
          reversibleAlternative="retire"
          busy={busy}
          error={error}
          onConfirm={handleDelete}
          onCancel={() => {
            setConfirming(false);
          }}
        />
      )}
    </>
  );
}
