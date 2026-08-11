/**
 * T041 — the add-target form (US1).
 *
 * ## The affirmation is a `Choice`, and it blocks submission
 *
 * FR-002 makes the attestation a precondition rather than a field, so the submit button is
 * disabled until the box is ticked — and the disabled state **names the blocking control**
 * in the button's own description, because a control that is disabled for a reason the user
 * cannot see is indistinguishable from one that is broken.
 *
 * The `Choice` primitive is used rather than a fourth hand-rolled checkbox. That primitive
 * exists precisely because Spec 002 shipped three copies and this screen was named as the
 * one that would make it four.
 *
 * ## The statement text is fetched, never hardcoded
 *
 * The server stores what the user was shown, verbatim (ruling D5). A copy of the wording in
 * this file would drift from the deployed setting on the first change, and the record would
 * then claim the user read something they never saw — with nothing able to detect it, since
 * the stored text would still be correct. So the form cannot submit before the statement
 * loads, and it says so rather than presenting a checkbox with nothing to agree to.
 *
 * ## Every refusal gets its own sentence
 *
 * `describeRefusal` maps the server's `rule` to a message that says what to do instead
 * (FR-007). A generic "invalid" would be the one outcome this whole screen exists to
 * prevent: the value rules here are unusual — carrier-grade NAT, public suffixes, a range
 * that merely *overlaps* reserved space — and a user cannot guess any of them.
 */

import { useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { Button } from '../../components/Button';
import { Choice, ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import styles from '../workspace.module.css';
import {
  TARGET_VALUE_MAX,
  createTarget,
  describeRefusal,
  fetchAttestationStatement,
} from '../../services/targets';
import type { AttestationStatement, Target, TargetKind } from '../../services/targets';

const KIND_OPTIONS: ChoiceOption<TargetKind>[] = [
  { value: 'domain', label: 'domain' },
  { value: 'address', label: 'address' },
  { value: 'range', label: 'range' },
];

/** What to type, per kind. Guessing the format is not part of the task. */
const PLACEHOLDER: Record<TargetKind, string> = {
  domain: 'example.com',
  address: '198.51.100.10',
  range: '198.18.0.0/24',
};

export interface AddTargetProps {
  projectId: string;
  projectName: string;
  onCreated: (target: Target) => void;
}

export function AddTarget({ projectId, projectName, onCreated }: AddTargetProps): JSX.Element {
  const [kind, setKind] = useState<TargetKind>('domain');
  const [value, setValue] = useState('');
  const [labels, setLabels] = useState('');
  const [affirmed, setAffirmed] = useState(false);
  const [statement, setStatement] = useState<AttestationStatement | null>(null);
  const [statementError, setStatementError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    void fetchAttestationStatement()
      .then((loaded) => {
        if (live) setStatement(loaded);
      })
      .catch(() => {
        if (live) {
          setStatementError(
            'The authorization statement could not be loaded, so a target cannot be added right now. Reload to try again.',
          );
        }
      });
    return () => {
      live = false;
    };
  }, []);

  const trimmed = value.trim();
  const ready = statement !== null;
  const canSubmit = ready && affirmed && trimmed.length > 0 && !submitting;

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    if (statement === null) return;

    setSubmitting(true);
    setError(null);
    try {
      const created = await createTarget(projectId, {
        kind,
        value: trimmed,
        statementVersion: statement.version,
        labels: labels
          .split(',')
          .map((label) => label.trim())
          .filter((label) => label.length > 0),
      });
      setValue('');
      setLabels('');
      // The affirmation is **not** carried over to the next target. It is a claim about
      // one host, and a ticked box that survives a successful submit would collect the
      // next one silently.
      setAffirmed(false);
      onCreated(created);
    } catch (err) {
      setError(describeRefusal(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section aria-labelledby="add-target-heading" className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 id="add-target-heading" className={styles.panelTitle}>
          Add a target to {projectName}
        </h2>
      </div>

      <form onSubmit={(e) => void onSubmit(e)} className={styles.stack}>
        <ChoiceGroup
          id="target-kind"
          legend="Kind"
          name="kind"
          options={KIND_OPTIONS}
          value={kind}
          onChange={setKind}
        />

        <Field
          id="target-value"
          label="Value"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
          }}
          maxLength={TARGET_VALUE_MAX}
          placeholder={PLACEHOLDER[kind]}
          required
          hint={`A ${kind === 'range' ? 'CIDR range' : kind}, for example ${PLACEHOLDER[kind]}.`}
        />

        <Field
          id="target-labels"
          label="Labels (optional)"
          value={labels}
          onChange={(e) => {
            setLabels(e.target.value);
          }}
          hint="Comma separated, for grouping targets later."
        />

        {statementError !== null && (
          <Notice tone="error" alert>
            {statementError}
          </Notice>
        )}

        {statement !== null && (
          <>
            {/* The exact text that will be stored, shown as its own quotation rather than
                paraphrased into the label — the record is of this wording. */}
            <blockquote className={styles.prose} id="attestation-statement">
              {statement.text}
            </blockquote>

            <Choice
              id="target-attestation"
              type="checkbox"
              checked={affirmed}
              onChange={(e) => {
                setAffirmed(e.target.checked);
              }}
              aria-describedby="attestation-statement"
              label="I confirm the statement above applies to this target"
            />
          </>
        )}

        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}

        <div className={styles.actions}>
          <Button
            type="submit"
            variant="primary"
            disabled={!canSubmit}
            aria-describedby="add-target-blocked"
          >
            {submitting ? 'Adding…' : 'Add target'}
          </Button>
          {/* Always rendered, so the reason a disabled button is disabled is never
              missing — and empty when nothing blocks, so it says nothing when there is
              nothing to say. `aria-live` because the sentence appears and disappears in
              response to the user's own typing and ticking. */}
          <p className={styles.rowNote} id="add-target-blocked" aria-live="polite">
            {blockingReason({ ready, affirmed, hasValue: trimmed.length > 0 })}
          </p>
        </div>
      </form>
    </section>
  );
}

function blockingReason(state: {
  ready: boolean;
  affirmed: boolean;
  hasValue: boolean;
}): string {
  if (!state.ready) return 'Waiting for the authorization statement.';
  if (!state.hasValue) return 'Enter a value to add.';
  if (!state.affirmed) return 'Confirm the authorization statement to add this target.';
  return '';
}
