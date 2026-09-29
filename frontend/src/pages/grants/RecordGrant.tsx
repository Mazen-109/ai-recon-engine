/**
 * T091 — the form that records an external authorization (US4).
 *
 * ## The three required fields are presented as what they are *for*
 *
 * Scope, evidence and expiry are what separate a grant from the checkbox constitution
 * v1.1.0 replaced, and each one has a hint saying why it exists rather than that it is
 * required. The distinction matters most on scope: there are two scope fields on this
 * form, and only one of them authorizes anything. A user told "scope is required" fills in
 * the statement — the free-text one, quoted from the program page — and is then refused
 * for a field they believe they completed. So the enforced one is labelled "In scope", sits
 * first, and the statement is labelled as the quotation it is.
 *
 * ## Scope is a textarea, one entry per line
 *
 * A repeatable single-line control would be the tidier component and the wrong one: a scope
 * is *pasted* out of a published program page, ten or forty lines at a time, and a form
 * that requires a click per entry is a form people transcribe badly. Lines are split and
 * trimmed here; blank lines are dropped rather than refused, because a trailing newline in
 * a paste is not something the user meant.
 *
 * The kind of each entry is **not** asked for. The server infers it from the shape — a `/`
 * is a prefix, an all-numeric dotted quad is an address — and validates every entry by
 * exactly the rules a target goes through. `POST /targets` does ask, because there the kind
 * decides the column and the uniqueness scope; here it would be a dropdown per line on a
 * form nobody would complete correctly.
 *
 * ## The expiry is a date input with no default
 *
 * Defaulting it to "ninety days from now" would be the friendly thing and would make the
 * `NOT NULL` unfalsifiable in practice: an expiry the user did not choose is an expiry
 * nobody agreed to. The field starts empty and submit stays disabled until it is filled.
 */

import { useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { Button } from '../../components/Button';
import { ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import styles from '../workspace.module.css';
import { GRANT_NAME_MAX, describeGrantRefusal, recordGrant, splitScope } from '../../services/grants';
import type { EvidenceKind, Grant, GrantKind } from '../../services/grants';

const KIND_OPTIONS: ChoiceOption<GrantKind>[] = [
  { value: 'bounty_program', label: 'bug bounty program' },
  { value: 'pentest_engagement', label: 'pentest engagement' },
  { value: 'customer_authorization', label: 'customer authorization' },
];

const EVIDENCE_OPTIONS: ChoiceOption<EvidenceKind>[] = [
  { value: 'url', label: 'a page on the web' },
  { value: 'document', label: 'a document we hold' },
];

const EVIDENCE_HINT: Record<EvidenceKind, string> = {
  url: 'The program page or scope page, as published. This is what a reviewer will open.',
  document:
    'The reference of the signed authorization as it is filed — a document id or storage key, not the document itself.',
};

export interface RecordGrantProps {
  onRecorded?: (grant: Grant) => void;
}

export function RecordGrant({ onRecorded }: RecordGrantProps): JSX.Element {
  const [kind, setKind] = useState<GrantKind>('bounty_program');
  const [name, setName] = useState('');
  const [evidenceKind, setEvidenceKind] = useState<EvidenceKind>('url');
  const [evidenceRef, setEvidenceRef] = useState('');
  const [scope, setScope] = useState('');
  const [scopeStatement, setScopeStatement] = useState('');
  const [expiresAt, setExpiresAt] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recorded, setRecorded] = useState<string | null>(null);

  const entries = splitScope(scope);
  const trimmedName = name.trim();
  const complete =
    trimmedName !== '' &&
    trimmedName.length <= GRANT_NAME_MAX &&
    evidenceRef.trim() !== '' &&
    entries.length > 0 &&
    expiresAt !== '';

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setRecorded(null);
    try {
      const grant = await recordGrant({
        kind,
        name: trimmedName,
        evidenceKind,
        evidenceRef: evidenceRef.trim(),
        scope: entries,
        scopeStatement: scopeStatement.trim() === '' ? null : scopeStatement.trim(),
        // A date input yields `YYYY-MM-DD`; the API takes a timestamp. End of day in the
        // user's own zone, because "expires on the 30th" means the 30th is still covered.
        expiresAt: new Date(`${expiresAt}T23:59:59`).toISOString(),
      });
      setRecorded(grant.name);
      setName('');
      setEvidenceRef('');
      setScope('');
      setScopeStatement('');
      setExpiresAt('');
      onRecorded?.(grant);
    } catch (caught) {
      setError(describeGrantRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="record-grant-heading" className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 id="record-grant-heading" className={styles.panelTitle}>
          Record an authorization
        </h2>
      </div>

      <p className={styles.prose}>
        A grant records a right to test assets you do not control — a bug bounty program, a
        pentest engagement, a customer’s written authorization. It needs a scope, an artifact
        somebody can check, and a date it stops being true.
      </p>

      <form
        onSubmit={(event) => {
          void handleSubmit(event);
        }}
      >
        <ChoiceGroup
          id="grant-kind"
          legend="Kind"
          name="grant-kind"
          scale="fixed"
          options={KIND_OPTIONS}
          value={kind}
          onChange={setKind}
        />

        <div className={styles.fieldRow}>
          <Field
            id="grant-name"
            label="Name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
            }}
            maxLength={GRANT_NAME_MAX + 1}
            hint={
              <span aria-live="polite">
                {trimmedName.length} / {GRANT_NAME_MAX}
                {trimmedName.length > GRANT_NAME_MAX ? ' — too long' : ''}
              </span>
            }
          />

          <Field
            id="grant-expires-at"
            label="Expires"
            type="date"
            value={expiresAt}
            onChange={(e) => {
              setExpiresAt(e.target.value);
            }}
            hint="Required. An authorization with no end date authorizes traffic forever."
          />
        </div>

        <div className={styles.textField}>
          <label className={styles.textLabel} htmlFor="grant-scope">
            In scope — one entry per line
          </label>
          <textarea
            id="grant-scope"
            className={styles.textarea}
            value={scope}
            onChange={(e) => {
              setScope(e.target.value);
            }}
            aria-describedby="grant-scope-hint"
          />
          <p id="grant-scope-hint" className={styles.rowNote}>
            Domains, addresses and CIDR ranges, as the program publishes them. These entries
            are what actually authorize a target — a target outside them cannot be attached.
            {entries.length > 0 ? ` ${String(entries.length)} entered.` : ''}
          </p>
        </div>

        <ChoiceGroup
          id="grant-evidence-kind"
          legend="The authorization is"
          name="grant-evidence-kind"
          scale="fixed"
          options={EVIDENCE_OPTIONS}
          value={evidenceKind}
          onChange={setEvidenceKind}
        />

        <Field
          id="grant-evidence-ref"
          label={evidenceKind === 'url' ? 'Link to the authorization' : 'Document reference'}
          value={evidenceRef}
          onChange={(e) => {
            setEvidenceRef(e.target.value);
          }}
          hint={EVIDENCE_HINT[evidenceKind]}
        />

        <div className={styles.textField}>
          <label className={styles.textLabel} htmlFor="grant-scope-statement">
            Scope as published (optional)
          </label>
          <textarea
            id="grant-scope-statement"
            className={styles.textarea}
            value={scopeStatement}
            onChange={(e) => {
              setScopeStatement(e.target.value);
            }}
            maxLength={4000}
            aria-describedby="grant-scope-statement-hint"
          />
          <p id="grant-scope-statement-hint" className={styles.rowNote}>
            The program’s own wording, kept verbatim for context. It is never enforced —
            the entries above are.
          </p>
        </div>

        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}

        {recorded !== null && (
          <Notice tone="success">
            {recorded} recorded. Attach the targets it covers from each target’s detail
            panel — recording the grant does not make anything scannable on its own.
          </Notice>
        )}

        <div className={styles.actions}>
          <Button type="submit" variant="primary" disabled={!complete || busy}>
            {busy ? 'Recording…' : 'Record authorization'}
          </Button>
        </div>
      </form>
    </section>
  );
}
