/**
 * T103 — managing carve-outs, on a target and on a grant (US5, FR-012 to FR-015, FR-043).
 *
 * ## One component for both owners
 *
 * A target's exclusions and a program's published out-of-scope list are the same list with
 * different consequences, and the difference is a sentence rather than a layout. Two
 * components would have been two copies of the add-refuse-remove cycle, and the copy that
 * saw less use would be the one that drifted.
 *
 * ## The removal is not behind a confirmation
 *
 * `ConfirmDelete` guards operations that destroy something irreplaceable. Removing an
 * exclusion destroys nothing: it *widens* scope back to what the target or grant already
 * authorized, and re-adding it is one line of typing. What the screen owes the user is the
 * consequence stated plainly before they act — which is what the sentence under the
 * heading does — not a modal that trains them to click through modals.
 *
 * That asymmetry is deliberate and worth stating, because the *dangerous* direction here is
 * the opposite of the usual one. Adding an exclusion is the safe act; removing one is what
 * puts hosts back in scope.
 *
 * ## Refusals are shown against the field, and the value is kept
 *
 * A rejected value stays in the input. The most common refusal is
 * `exclusion_outside_target`, whose fix is usually "add this to a different target" — and a
 * form that cleared the field would make the user retype the thing they were told was in
 * the wrong place.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import styles from '../workspace.module.css';
import {
  EXCLUSION_VALUE_MAX,
  addExclusion,
  describeExclusionRefusal,
  removeExclusion,
} from '../../services/exclusions';
import type { Exclusion, ExclusionOwner } from '../../services/exclusions';

export interface ExclusionsProps {
  owner: ExclusionOwner;
  exclusions: Exclusion[];
  /** Handed the new set, so the panel above re-renders from what the server accepted. */
  onChanged: (exclusions: Exclusion[]) => void;
}

/** The heading and the two sentences that differ by owner. Everything else is shared. */
const COPY = {
  target: {
    heading: 'Exclusions',
    empty:
      'None. Every host inside this target is in scope, subject to its authorization basis.',
    hint: 'A hostname, an address, or a subnet inside this target. An exclusion outranks every inclusion and inheritance rule it matches, across this whole organization — not only under this target.',
  },
  grant: {
    heading: 'Out of scope',
    empty:
      'Nothing carved out. A program’s published out-of-scope list belongs here rather than copied onto every target it covers.',
    hint: 'A hostname, an address, or a subnet inside this authorization’s declared scope. It outranks the scope above and applies everywhere this organization resolves a host.',
  },
} as const;

export function Exclusions({ owner, exclusions, onChanged }: ExclusionsProps): JSX.Element {
  const [value, setValue] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const copy = COPY[owner.level];
  const fieldId = `exclusion-value-${owner.level === 'target' ? owner.targetId : owner.grantId}`;

  async function handleAdd(event: FormEvent): Promise<void> {
    event.preventDefault();
    const entered = value.trim();
    if (entered === '') return;
    setBusy(true);
    setError(null);
    try {
      const created = await addExclusion(owner, entered);
      onChanged([...exclusions, created]);
      setValue('');
    } catch (caught) {
      setError(describeExclusionRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(exclusion: Exclusion): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      await removeExclusion(owner, exclusion.id);
      onChanged(exclusions.filter((row) => row.id !== exclusion.id));
    } catch (caught) {
      setError(describeExclusionRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h3 className={styles.groupTitle}>{copy.heading}</h3>

      {exclusions.length === 0 ? (
        <p className={styles.prose}>{copy.empty}</p>
      ) : (
        <ul className={styles.stack} aria-label={copy.heading}>
          {exclusions.map((exclusion) => (
            <li key={exclusion.id} className={styles.actions}>
              <span className={styles.technical}>{exclusion.value}</span>
              <p className={styles.rowNote}>{exclusion.kind}</p>
              <Button
                disabled={busy}
                onClick={() => {
                  void handleRemove(exclusion);
                }}
                // Named, not "Remove": a list of identical buttons is a list a screen
                // reader announces identically, and this one puts hosts back in scope.
                aria-label={`Stop excluding ${exclusion.value}`}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}

      <form
        onSubmit={(event) => {
          void handleAdd(event);
        }}
      >
        <Field
          id={fieldId}
          label="Exclude a host, address, or subnet"
          hint={copy.hint}
          error={error}
          value={value}
          maxLength={EXCLUSION_VALUE_MAX}
          onChange={(event) => {
            setValue(event.target.value);
          }}
        />
        <div className={styles.actions}>
          <Button type="submit" variant="primary" disabled={busy || value.trim() === ''}>
            {busy ? 'Saving…' : 'Add exclusion'}
          </Button>
        </div>
      </form>
    </>
  );
}
