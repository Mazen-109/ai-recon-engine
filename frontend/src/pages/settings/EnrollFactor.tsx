/**
 * Spec 005 T034 — enrolling (or replacing) an authenticator app.
 *
 * **Setup starts on a click, not on mount.** Starting creates a pending enrollment with a
 * fresh secret and replaces any earlier one, so a request fired by an effect would run
 * twice under StrictMode's double mount and leave the page showing a secret the server had
 * already replaced: every code from it would then fail. A button makes the request exactly
 * once without needing `useOncePerKey` for it.
 *
 * The QR code is the server's SVG shown as an image (`data:` URI), not inserted as markup,
 * so nothing in it can run on this page. The secret is shown beside it for manual entry.
 *
 * Proving it needs the acknowledgement that recovery without codes takes seven days
 * (FR-028). On the first factor the server returns ten recovery codes, once, and they are
 * shown in `RecoveryCodes`, which cannot be left until the user says they saved them.
 */
import { useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { RecoveryCodes } from './RecoveryCodes';
import { useReauthentication } from './useReauthentication';
import { FACTOR_LABELS } from './factorLabels';
import { Button } from '../../components/Button';
import { Choice } from '../../components/Choice';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { factorKindSchema } from '../../lib/schemas';
import type { PendingEnrollment, SecondFactorOverview } from '../../lib/schemas';
import { describeProblem } from '../../services/auth';
import { getOverview, proveEnrollment, startEnrollment } from '../../services/factors';
import styles from '../workspace.module.css';

export function EnrollFactorPage(): JSX.Element {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const parsedKind = factorKindSchema.safeParse(params.get('kind'));
  const kind = parsedKind.success ? parsedKind.data : 'totp';

  const [overview, setOverview] = useState<SecondFactorOverview | null>(null);
  const [pending, setPending] = useState<PendingEnrollment | null>(null);
  const [code, setCode] = useState('');
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    void getOverview()
      .then((result) => {
        if (!cancelled) setOverview(result);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const replacing = overview?.factors.some((f) => f.kind === kind) ?? false;
  const { run, dialog } = useReauthentication((overview?.factors.length ?? 0) > 0);

  async function begin(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      const started = await run(() => startEnrollment(kind));
      if (started !== undefined) setPending(started);
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setBusy(false);
    }
  }

  async function activate(event: FormEvent): Promise<void> {
    event.preventDefault();
    const entered = code.replace(/\s+/g, '');
    setBusy(true);
    setError(null);
    try {
      const activated = await run(() => proveEnrollment(kind, entered));
      if (activated === undefined) return;
      if (activated.recovery_codes !== null) {
        setCodes(activated.recovery_codes);
      } else {
        void navigate('/settings/security');
      }
    } catch (err) {
      setError(describeProblem(err));
      setCode('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>
          {replacing ? 'Replace your' : 'Add an'} {FACTOR_LABELS[kind].toLowerCase()}
        </h1>
      </div>

      <section aria-labelledby="enroll-heading" className={styles.panel}>
        <h2 id="enroll-heading" className={styles.panelTitle}>
          {pending === null ? 'Before you start' : 'Scan, then enter a code'}
        </h2>

        {pending === null ? (
          <div className={styles.stack}>
            <p className={styles.prose}>
              You need an authenticator app on your phone. Setting one up shows a QR code and a
              secret; nothing changes until you enter a code from the app.
              {replacing ? ' Your current authenticator keeps working until then.' : ''}
            </p>
            <div className={styles.actions}>
              <Link to="/settings/security" className={styles.panelLink}>
                Cancel
              </Link>
              <Button
                variant="primary"
                loading={busy}
                onClick={() => {
                  void begin();
                }}
              >
                Begin setup
              </Button>
            </div>
          </div>
        ) : (
          <form onSubmit={(e) => void activate(e)} noValidate className={styles.stack}>
            {pending.totp_qr_svg != null && (
              <img
                className={styles.qr}
                src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(pending.totp_qr_svg)}`}
                alt="QR code to scan with your authenticator app"
                width={200}
                height={200}
              />
            )}
            {pending.totp_secret != null && (
              <p className={styles.prose}>
                Can't scan it? Enter this key instead:{' '}
                <span className={styles.technical}>{pending.totp_secret}</span>
              </p>
            )}
            <Field
              id="enroll-code"
              label="Authentication code"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={7}
              value={code}
              onChange={(e) => {
                setCode(e.target.value);
              }}
              required
            />
            <Choice
              id="enroll-acknowledge"
              type="checkbox"
              label="I understand that without my recovery codes, recovering this account takes 7 days."
              checked={acknowledged}
              onChange={(e) => {
                setAcknowledged(e.target.checked);
              }}
            />
            <div className={styles.actions}>
              <Button
                type="submit"
                variant="primary"
                loading={busy}
                disabled={!acknowledged || code.trim() === ''}
              >
                Turn on
              </Button>
            </div>
          </form>
        )}

        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}
      </section>

      {dialog}
      {codes !== null && (
        <RecoveryCodes
          codes={codes}
          onDone={() => {
            setCodes(null);
            void navigate('/settings/security');
          }}
        />
      )}
    </main>
  );
}
