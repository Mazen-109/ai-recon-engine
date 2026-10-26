/**
 * Spec 005 T034 — security settings: the account's second factors and recovery codes.
 *
 * Reads `GET /me/second-factors` and links to enrollment. It changes nothing itself, so it
 * needs no confirmation; the changes it links to ask for one when the server says so
 * (`Reauthenticate.tsx`).
 *
 * Each kind the deployment offers (`enrollable`) and the account does not hold gets an add
 * link. Email codes are offered only beside an authenticator or text message codes
 * (FR-032); until then they are shown disabled, with the reason. A texted factor is shown
 * only by the last two digits of its number (FR-031). Replace goes through the same
 * enrollment as adding: starting a factor of a kind already held is how it is replaced
 * (US3), and the old one keeps working until the new one is proved.
 *
 * **Removing a factor** is asked for once in a dialog, behind the five-minute confirmation,
 * and ends every other session (FR-021). Removing the last authenticator or text message
 * codes while email codes are on is refused by the server as `email_would_be_alone`; a
 * second dialog says email goes too, and only its confirmation removes both (FR-038, D13).
 *
 * **A new set of recovery codes** voids every current one (FR-017), so it is asked for once
 * more in a dialog, behind the five-minute confirmation, and shown once like the first set.
 * A pending delayed recovery is announced by the shell above this page, as on every
 * signed-in screen, so it is not repeated here.
 *
 * The enrollment links are literals, one per kind, because `route-reachability.test.ts`
 * finds a route's links by reading them.
 */
import { useEffect, useState } from 'react';
import type { JSX } from 'react';
import { Link } from 'react-router-dom';

import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { RecoveryCodes } from './RecoveryCodes';
import { FACTOR_LABELS, maskedPhone } from './factorLabels';
import { useReauthentication } from './useReauthentication';
import { formatWhen } from '../../lib/format';
import type { FactorKind, SecondFactorOverview } from '../../lib/schemas';
import { describeProblem, problemCode } from '../../services/auth';
import { getOverview, regenerateRecoveryCodes, removeFactor } from '../../services/factors';
import styles from '../workspace.module.css';

function AddFactors({ overview }: { overview: SecondFactorOverview }): JSX.Element | null {
  const held = new Set<FactorKind>(overview.factors.map((f) => f.kind));
  const offered = (kind: FactorKind): boolean =>
    overview.enrollable.includes(kind) && !held.has(kind);
  const emailWaits =
    overview.enrollable.length > 0 &&
    !held.has('email_code') &&
    !held.has('totp') &&
    !held.has('sms_code');
  if (!offered('totp') && !offered('sms_code') && !offered('email_code') && !emailWaits) {
    return null;
  }
  return (
    <ul className={styles.cardStack} aria-label="Add a second factor">
      {offered('totp') && (
        <li>
          <Link to="/settings/security/enroll?kind=totp" className={styles.panelLink}>
            Add an authenticator app
          </Link>
        </li>
      )}
      {offered('sms_code') && (
        <li>
          <Link to="/settings/security/enroll?kind=sms_code" className={styles.panelLink}>
            Add text message codes
          </Link>
        </li>
      )}
      {offered('email_code') ? (
        <li>
          <Link to="/settings/security/enroll?kind=email_code" className={styles.panelLink}>
            Add email codes
          </Link>
        </li>
      ) : (
        emailWaits && (
          <li className={styles.prose}>
            Email codes can't be your only second factor. Add an authenticator app or text message
            codes first.
          </li>
        )
      )}
    </ul>
  );
}

export function SecurityPage(): JSX.Element {
  const [overview, setOverview] = useState<SecondFactorOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [removing, setRemoving] = useState<FactorKind | null>(null);
  const [cascade, setCascade] = useState<FactorKind | null>(null);
  const [removeBusy, setRemoveBusy] = useState(false);
  const [removed, setRemoved] = useState<string | null>(null);
  const { run, dialog } = useReauthentication(overview?.factors ?? []);

  async function generate(): Promise<void> {
    setGenerating(true);
    setError(null);
    try {
      const issued = await run(regenerateRecoveryCodes);
      setConfirming(false);
      if (issued !== undefined) setCodes(issued.codes);
    } catch (err) {
      setConfirming(false);
      setError(describeProblem(err));
    } finally {
      setGenerating(false);
    }
  }

  async function remove(kind: FactorKind, confirmEmailRemoval: boolean): Promise<void> {
    setRemoveBusy(true);
    setError(null);
    try {
      const after = await run(() => removeFactor(kind, confirmEmailRemoval));
      setRemoving(null);
      setCascade(null);
      if (after !== undefined) {
        setOverview(after);
        setRemoved(
          `${FACTOR_LABELS[kind]}${confirmEmailRemoval ? ' and email codes' : ''} removed. ` +
            'Other devices were signed out.',
        );
      }
    } catch (err) {
      setRemoving(null);
      if (problemCode(err) === 'email_would_be_alone') setCascade(kind);
      else setError(describeProblem(err));
    } finally {
      setRemoveBusy(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    getOverview()
      .then((result) => {
        if (!cancelled) setOverview(result);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeProblem(err));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>Security</h1>
      </div>

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}
      {removed !== null && <Notice tone="success">{removed}</Notice>}

      <section aria-labelledby="factors-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="factors-heading" className={styles.panelTitle}>
            Second factor
          </h2>
        </div>
        {overview === null && error === null ? (
          <Skeleton lines={3} label="Loading your second factors" />
        ) : overview !== null && overview.factors.length === 0 ? (
          <div className={styles.stack}>
            <p className={styles.prose}>
              A second factor asks for a code from your phone after your password, so a stolen
              password alone cannot sign in.
            </p>
            <AddFactors overview={overview} />
          </div>
        ) : overview !== null ? (
          <div className={styles.stack}>
            <dl className={styles.detailList}>
              {overview.factors.map((factor) => (
                <div key={factor.kind} className={styles.detailRow}>
                  <dt className={styles.detailLabel}>{FACTOR_LABELS[factor.kind]}</dt>
                  <dd className={styles.detailValue}>
                    {factor.kind === 'sms_code' ? `${maskedPhone(factor.phone_last_digits)}. ` : ''}
                    Added {formatWhen(factor.proved_at)}
                    {factor.last_used_at !== null
                      ? `, last used ${formatWhen(factor.last_used_at)}`
                      : ', not used yet'}
                    {'. '}
                    <Link
                      to={`/settings/security/enroll?kind=${factor.kind}`}
                      className={styles.panelLink}
                    >
                      Replace
                    </Link>{' '}
                    <Button
                      variant="destructive"
                      aria-label={`Remove ${FACTOR_LABELS[factor.kind].toLowerCase()}`}
                      onClick={() => {
                        setRemoved(null);
                        setRemoving(factor.kind);
                      }}
                    >
                      Remove
                    </Button>
                  </dd>
                </div>
              ))}
            </dl>
            <p className={styles.prose}>
              {overview.recovery_codes_remaining} of 10 recovery codes unused. Each signs you in
              once if you lose your second factor.
            </p>
            <div className={styles.actions}>
              <Button
                onClick={() => {
                  setConfirming(true);
                }}
              >
                Generate new codes
              </Button>
            </div>
            <AddFactors overview={overview} />
          </div>
        ) : null}
      </section>

      {confirming && (
        <Dialog
          titleId="regenerate-title"
          title="Generate new recovery codes?"
          busy={generating}
          onCancel={() => {
            setConfirming(false);
          }}
        >
          <div className={styles.stack}>
            <p className={styles.prose}>
              Every recovery code you have now will stop working at once, and ten new ones are shown
              here, once.
            </p>
            <div className={styles.actions}>
              <Button
                onClick={() => {
                  setConfirming(false);
                }}
                disabled={generating}
              >
                Cancel
              </Button>
              <Button
                variant="primary"
                loading={generating}
                onClick={() => {
                  void generate();
                }}
              >
                Generate
              </Button>
            </div>
          </div>
        </Dialog>
      )}
      {removing !== null && (
        <Dialog
          titleId="remove-title"
          title={`Remove your ${FACTOR_LABELS[removing].toLowerCase()}?`}
          busy={removeBusy}
          onCancel={() => {
            setRemoving(null);
          }}
        >
          <div className={styles.stack}>
            <p className={styles.prose}>
              It stops working at once, and every other device signed in to your account is signed
              out.
            </p>
            <div className={styles.actions}>
              <Button
                onClick={() => {
                  setRemoving(null);
                }}
                disabled={removeBusy}
              >
                Cancel
              </Button>
              <Button
                variant="destructive"
                loading={removeBusy}
                onClick={() => {
                  void remove(removing, false);
                }}
              >
                Remove
              </Button>
            </div>
          </div>
        </Dialog>
      )}
      {cascade !== null && (
        <Dialog
          titleId="cascade-title"
          title="Remove email codes too?"
          busy={removeBusy}
          onCancel={() => {
            setCascade(null);
          }}
        >
          <div className={styles.stack}>
            <p className={styles.prose}>
              Removing your {FACTOR_LABELS[cascade].toLowerCase()} also removes email codes, because
              email can't be your only second factor. Your account will then ask for your password
              alone.
            </p>
            <div className={styles.actions}>
              <Button
                onClick={() => {
                  setCascade(null);
                }}
                disabled={removeBusy}
              >
                Keep both
              </Button>
              <Button
                variant="destructive"
                loading={removeBusy}
                onClick={() => {
                  void remove(cascade, true);
                }}
              >
                Remove both
              </Button>
            </div>
          </div>
        </Dialog>
      )}
      {dialog}
      {codes !== null && (
        <RecoveryCodes
          codes={codes}
          onDone={() => {
            setCodes(null);
            void getOverview()
              .then(setOverview)
              .catch(() => undefined);
          }}
        />
      )}
    </main>
  );
}
