/**
 * T075 — proving control of a domain (US3).
 *
 * ## DNS TXT is the default, and the reason is not preference
 *
 * The HTTP file method makes this service fetch a URL on a host the user nominated, which
 * is server-side request forgery by construction and is hardened as such on the backend
 * (research R6). The DNS method has none of that exposure. Both are supported because the
 * constitution names both and some tenants cannot publish DNS for a domain they genuinely
 * control — so the choice is offered, with the safer one preselected and the other's cost
 * stated rather than hidden. A default that is silently safer teaches nothing; a default
 * that says why is a control the user can reason about.
 *
 * ## The record is shown to be copied, not to be read
 *
 * The value is a 43-character random token inside a fixed prefix, and a user retyping it
 * will get it wrong — which surfaces as `record_mismatch`, a failure that looks like the
 * product's fault and is really a transcription error. So each half is a readonly input
 * with its own copy button: readonly rather than plain text because a browser can select
 * an input's contents on focus and a `<code>` block cannot, which is what keeps this usable
 * when the clipboard API is unavailable.
 *
 * **Copy failure is reported.** `navigator.clipboard` is absent over plain HTTP and blocked
 * by permission policy in some embeds, and a copy button that silently does nothing is
 * worse than no button — the user walks away believing they have the value.
 *
 * ## Four outcomes, four sentences
 *
 * FR-022's four failure outcomes are four situations a user fixes differently, and
 * `describeOutcome` keeps them distinct. `lookup_failed` in particular must not read as the
 * user's mistake: nothing about their record needs changing.
 *
 * ## The token is held, never re-fetched
 *
 * `expected_record` is disclosed exactly once, by the issue response. The detail endpoint
 * does not return it. So this component holds the challenge in state and a reload means
 * reissuing — which is why the challenge is not thrown away on a failed check, and why the
 * screen says the record is still live.
 */

import { useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { Notice } from '../../components/Notice';
import styles from '../workspace.module.css';
import {
  checkVerification,
  describeOutcome,
  describeRefusal,
  issueChallenge,
} from '../../services/targets';
import type { Challenge, VerificationMethod, VerificationResult } from '../../services/targets';

export interface VerifyTargetProps {
  projectId: string;
  targetId: string;
  /** The canonical value, shown so the user can confirm which name they are proving. */
  targetValue: string;
  onClose: () => void;
  /** Called once a check succeeds, so the surrounding screen can reload the target. */
  onVerified?: () => void;
}

const METHOD_OPTIONS: ChoiceOption<VerificationMethod>[] = [
  { value: 'dns_txt', label: 'DNS TXT record (recommended)' },
  { value: 'http_file', label: 'File served over HTTP' },
];

/** What the user has to do, per method. Stated before they commit to one. */
const METHOD_HINT: Record<VerificationMethod, string> = {
  dns_txt:
    'You publish a TXT record in the domain’s zone. Nothing is fetched from your servers.',
  http_file:
    'You serve a file at a fixed path. This asks our servers to make a request to your host, so it is checked more restrictively — redirects are refused and the response is never shown back to you.',
};

export function VerifyTargetPanel({
  projectId,
  targetId,
  targetValue,
  onClose,
  onVerified,
}: VerifyTargetProps): JSX.Element {
  const [method, setMethod] = useState<VerificationMethod>('dns_txt');
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [result, setResult] = useState<VerificationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const verified = result?.outcome === 'succeeded';

  async function handleIssue(): Promise<void> {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setChallenge(await issueChallenge(projectId, targetId, method));
    } catch (caught) {
      setError(describeRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleCheck(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      const checked = await checkVerification(projectId, targetId);
      setResult(checked);
      if (checked.outcome === 'succeeded') onVerified?.();
    } catch (caught) {
      setError(describeRefusal(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="verify-target-heading" className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 id="verify-target-heading" className={styles.panelTitle}>
          Verify {targetValue}
        </h2>
        <Button onClick={onClose}>Close</Button>
      </div>

      <p className={styles.prose}>
        Publishing this challenge proves you control {targetValue}. Until something proves
        it, the target is in scope and still not scannable — an authorization claim is not a
        basis.
      </p>

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}

      {challenge === null ? (
        <div className={styles.stack}>
          <ChoiceGroup
            id="verify-method"
            name="verify-method"
            legend="How would you like to prove it?"
            options={METHOD_OPTIONS}
            value={method}
            onChange={setMethod}
            hint={METHOD_HINT[method]}
          />
          <div className={styles.actions}>
            <Button
              variant="primary"
              loading={busy}
              onClick={() => {
                void handleIssue();
              }}
            >
              Get the record to publish
            </Button>
          </div>
        </div>
      ) : (
        <div className={styles.stack}>
          <h3 className={styles.groupTitle}>Publish this</h3>
          {challenge.method === 'dns_txt' ? (
            <CopyRow
              id="verify-record-name"
              label="Record name"
              value={challenge.record_name ?? ''}
            />
          ) : (
            <CopyRow id="verify-record-path" label="File path" value={challenge.record_name ?? ''} />
          )}
          <CopyRow
            id="verify-record-value"
            label={challenge.method === 'dns_txt' ? 'Record value' : 'File contents'}
            value={challenge.expected_record}
          />
          <p className={styles.prose}>
            This challenge is live until {formatWhen(challenge.expires_at)}. It stays live if
            a check does not find it yet, so you can publish and check again without starting
            over.
          </p>

          <div className={styles.actions}>
            <Button
              variant="primary"
              loading={busy}
              disabled={verified}
              onClick={() => {
                void handleCheck();
              }}
            >
              Check now
            </Button>
          </div>

          {result !== null && (
            <Notice
              tone={
                result.outcome === 'succeeded'
                  ? 'success'
                  : result.outcome === 'lookup_failed' || result.outcome === 'refused_rate_limit'
                    ? 'warning'
                    : 'error'
              }
              status={result.outcome === 'succeeded'}
              alert={result.outcome !== 'succeeded'}
            >
              <p>{describeOutcome(result.outcome)}</p>
              {result.observed_evidence != null && result.observed_evidence !== '' && (
                <p>
                  {/* What was found, as the server recorded it. Never the expected value,
                      and for the HTTP method never the response body. */}
                  Found: <span className={styles.technical}>{result.observed_evidence}</span>
                </p>
              )}
            </Notice>
          )}
        </div>
      )}
    </section>
  );
}

/**
 * A readonly value with a copy button and a spoken result.
 *
 * The status message is `role="status"` rather than a tooltip or a colour change on the
 * button: the outcome of pressing copy is not visible anywhere else, so a user who cannot
 * see the button change has no way to know whether it worked.
 */
function CopyRow({ id, label, value }: { id: string; label: string; value: string }): JSX.Element {
  const [said, setSaid] = useState<string | null>(null);

  async function copy(): Promise<void> {
    try {
      await navigator.clipboard.writeText(value);
      setSaid('Copied.');
    } catch {
      // Absent over plain HTTP, and blocked by permission policy in some embeds. The
      // input beside this is readonly rather than a code block precisely so this path
      // leaves the user somewhere to go.
      setSaid('Could not copy automatically — select the value and copy it.');
    }
  }

  return (
    <div className={styles.fieldRow}>
      <label className={styles.textLabel} htmlFor={id}>
        {label}
      </label>
      <input
        id={id}
        className={styles.technical}
        readOnly
        value={value}
        onFocus={(event) => {
          event.currentTarget.select();
        }}
      />
      <Button
        onClick={() => {
          void copy();
        }}
        aria-label={`Copy ${label.toLowerCase()}`}
      >
        Copy
      </Button>
      <span role="status" className={styles.rowNote}>
        {said}
      </span>
    </div>
  );
}

/** ISO in, readable out — the same rendering the detail panel uses. */
function formatWhen(value: string): string {
  return value.slice(0, 16).replace('T', ' ');
}
