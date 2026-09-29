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

/**
 * What to type, per kind — as a **shape, not a value**, for the two kinds where no honest
 * value exists.
 *
 * These read `198.51.100.10` and `198.18.0.0/24` until T121, and both are values this form
 * refuses: TEST-NET-2 (RFC 5737) and the RFC 2544 benchmarking block are both on the
 * denylist, so the product was suggesting exactly what it would reject. Research R9
 * predicted this trap for test fixtures — every RFC 5737 / RFC 3849 range is non-global —
 * and it landed in the UI instead, where the cost is a user who types what they were shown
 * and is told it is reserved.
 *
 * The trap has no way out that keeps a literal value. An example must be recognisable as
 * an example, which is what the documentation ranges are *for*; it must also be
 * acceptable, which no documentation range is. The only remaining literals are somebody's
 * real production addresses, and a scanner whose add-target form suggests a third party's
 * netblock is teaching the wrong habit on the one screen where scope is chosen.
 *
 * So the address and range hints describe the notation and stop. `example.com` stays: it
 * is a real registrable name under a real suffix, it passes validation, and RFC 2606
 * reserves it for precisely this.
 */
const PLACEHOLDER: Record<TargetKind, string> = {
  domain: 'example.com',
  address: 'a routable IP address',
  range: 'a routable CIDR block',
};

/**
 * The rule behind each kind, in one line.
 *
 * Separate from the placeholder because the two stopped being one sentence when the
 * placeholders became shapes: `A range, for example a routable CIDR block.` is not English.
 * More usefully, the interesting half of each rule was never the format — it is *which
 * values are refused*, and that is what a user cannot guess. Saying so before submission
 * is cheaper than a round trip that names a category.
 *
 * **No size cap is quoted here.** It is operator configuration the browser does not
 * receive, so a number in this string would be a second copy of a setting, correct only
 * until someone changes it. The refusal carries the real cap and the submitted size, which
 * is where a number can be true.
 */
const HINT: Record<TargetKind, string> = {
  domain: 'A domain name, for example example.com. Public suffixes and reserved names are refused.',
  address:
    'A publicly routable IPv4 or IPv6 address. Private, loopback, carrier-grade NAT and ' +
    'documentation addresses are refused.',
  range:
    'A block in CIDR notation. Blocks over the size limit, or overlapping reserved space ' +
    'at any point, are refused — the refusal names which.',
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
          hint={HINT[kind]}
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
